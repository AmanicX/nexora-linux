#!/usr/bin/env python3
"""Package search and guarded operations for the isolated Noctalia launcher."""

import json
import fcntl
import errno
from html.parser import HTMLParser
from io import BytesIO
import ipaddress
import os
from pathlib import Path
import pty
import re
import select
import shlex
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import termios
import struct
import uuid
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from PIL import Image, UnidentifiedImageError

TUI = {
    "btop": "Resource monitor",
    "fastfetch": "System information",
    "fzf": "Fuzzy finder",
    "htop": "Process monitor",
    "lazygit": "Git interface",
    "mc": "Midnight Commander file manager",
    "micro": "Terminal text editor",
    "neovim": "Text editor",
    "ranger": "File manager",
    "yazi": "File manager",
}
# Starter rows for an empty official-repository search. Any typed query
# searches the full repository, not just this short browse list.
POPULAR = (
    "vlc", "firefox", "chromium", "gimp", "inkscape", "krita",
    "libreoffice-fresh", "obs-studio", "mpv", "audacity",
    "blender", "kdenlive", "telegram-desktop", "thunderbird",
    "filezilla", "keepassxc", "qbittorrent", "steam", "discord",
)
NAME = re.compile(r"^[a-zA-Z0-9@._+:-]{1,120}$")
WEBAPP_ID = re.compile(r"^apex-webapp-([a-f0-9]{16})[.]desktop$")
LEGACY_WEBAPP = re.compile(r'Exec=helium-browser --app="([^"]+)"')
WEBAPP_BROWSER = re.compile(r'Exec=[^ ]+/nexora-webapp-browser "([^"]+)"')
OLD_WEBAPP_BROWSER = re.compile(r'Exec=[^ ]+/eva-webapp-browser "([^"]+)"')
WEBKIT_WEBAPP = re.compile(r'Exec=[^ ]+/eva-webapp --id=[a-f0-9]{16} --url="([^"]+)"')
ACTIVE_CHILD = None
ACTIVE_STATUS_PATH = None
ACTIVE_AUR = False
MAX_BATCH = 20


def aur_helper():
    """Prefer paru when both helpers are available; yay is equally supported."""
    for helper in ("paru", "yay"):
        if shutil.which(helper):
            return helper
    raise RuntimeError("Install paru or yay to search and install AUR packages")


class Cancelled(Exception):
    pass


def install_targets(text):
    """Parse quoted or space-separated package names; never invoke a shell."""
    try:
        names = shlex.split(text)
    except ValueError as exc:
        raise ValueError("Unclosed quote in package list") from exc
    if not 1 <= len(names) <= MAX_BATCH or any(
        not NAME.fullmatch(name) or name.startswith("-") for name in names
    ):
        raise ValueError(f"Enter 1–{MAX_BATCH} valid package names")
    return list(dict.fromkeys(names))


def package_details(category, names):
    if category not in {"repo", "aur"}:
        raise ValueError("Package details are only available for repo and AUR")
    result = []
    for name in names:
        if not NAME.fullmatch(name) or name.startswith("-"):
            raise ValueError("Invalid package name")
        argv = ("pacman", "-Si", "--", name) if category == "repo" else (
            aur_helper(), "-Si", "--aur", "--", name
        )
        info = command(*argv)
        fields = {}
        if not info.returncode:
            for line in info.stdout.splitlines():
                key, sep, value = line.partition(":")
                if sep:
                    fields[key.strip()] = value.strip()
        result.append({
            "name": name,
            "description": fields.get("Description", ""),
            "version": fields.get("Version", ""),
            # Package download only; dependency sizes are not included.
            "download": fields.get("Download Size", "") if category == "repo" else "",
            "installed_size": fields.get("Installed Size", ""),
        })
    return result


def operation_phase(text, category):
    """Translate recent pacman/makepkg output to a truthful coarse activity label."""
    lines = text.lower().splitlines()
    for line in reversed(lines):
        if "running post-transaction hooks" in line or (
            line.startswith("(") and ".hook" in line
        ):
            return "Finishing package hooks…"
        if "transaction completed" in line:
            return "Finishing installation…"
        installed = re.search(r"\b(?:installing|upgrading) ([a-z0-9@._+:-]+)", line)
        if installed:
            return f"Installing {installed.group(1)}…"
        if "loading packages" in line:
            return "Installing packages…"
        if "downloading " in line or "retrieving " in line:
            return "Downloading packages…"
        if category == "aur" and (
            "starting build" in line or "build()" in line or "making package" in line
        ):
            return "Building AUR packages…"
    return ""


class PackageProgress:
    """Count completed pacman install steps, including selected apps and dependencies.

    Pacman prints the next numbered transaction step after completing the
    previous one. The last step is only complete once the command succeeds.
    """

    STEP = re.compile(r"^\s*\(\s*(\d+)/(\d+)\)\s+(?:installing|upgrading|reinstalling)\s+(\S+)", re.I)
    NUMBERED_STEP = re.compile(r"^\s*\(\s*(\d+)/(\d+)\)")
    ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

    def __init__(self, selected):
        self.selected = set(selected)
        self.completed = set()
        self.active = None
        self.active_step = None
        self.partial = ""
        self.transaction_done = 0
        self.transaction_total = 0

    def feed(self, text):
        self.partial += self.ANSI.sub("", text).replace("\r", "\n")
        *lines, self.partial = self.partial.split("\n")
        for line in lines:
            numbered = self.NUMBERED_STEP.match(line)
            if numbered:
                step = tuple(map(int, numbered.groups()))
                if self.active is not None and step != self.active_step:
                    self.transaction_done += 1
                    if self.active in self.selected and self.transaction_done < self.transaction_total:
                        self.completed.add(self.active)
                match = self.STEP.match(line)
                if step != self.active_step or self.active is None:
                    self.active = match.group(3) if match else None
                    self.active_step = step
                if match:
                    self.transaction_total = int(match.group(2))
        return len(self.completed)


class RepoDownloadPlan:
    """Observe new package data written to pacman's cache during this operation."""

    def __init__(self, packages, caches):
        self.packages = []  # (filename, expected bytes, initial partial bytes)
        self.caches = caches
        for filename, expected in packages:
            complete, partial = self.file_bytes(filename, expected)
            if not complete:  # A complete archive existed before this install.
                self.packages.append((filename, expected, partial))
        self.total = sum(size - initial for _, size, initial in self.packages)

    def file_bytes(self, filename, expected):
        partial_bytes = 0
        for cache in self.caches:
            target = cache / filename
            try:
                if target.is_file() and not target.is_symlink():
                    size = target.stat().st_size
                    if size >= expected:
                        return True, expected
                partial = cache / (filename + ".part")
                if partial.is_file() and not partial.is_symlink():
                    partial_bytes = max(partial_bytes, partial.stat().st_size)
            except OSError:
                continue
        return False, min(partial_bytes, expected)

    def snapshot(self):
        downloaded = 0
        complete = 0
        for filename, expected, initial in self.packages:
            finished, current = self.file_bytes(filename, expected)
            if finished:
                downloaded += expected - initial
                complete += 1
            else:
                # Existing resume data is not a new download. Never count it
                # as transfer that happened while this popup was open.
                downloaded += min(expected - initial, max(0, current - initial))
        return {
            "download_bytes": downloaded,
            "download_total": self.total,
            "download_files_done": complete,
            "download_files_total": len(self.packages),
        }

class PacmanTransfer:
    """Parse pacman's real TTY download percentage, not private cache files."""

    ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
    PERCENT = re.compile(r"(?<!\d)(\d{1,3})%\s*$")
    TOTAL = re.compile(r"\bTotal\s+\((\d+)/(\d+)\)")

    def __init__(self, plan):
        self.plan = plan
        self.pending = ""
        self.percent = None
        self.completed = 0

    def feed(self, text):
        self.pending += self.ANSI.sub("", text)
        *lines, self.pending = re.split(r"[\r\n]", self.pending)
        # A terminal redraw may end at the current cursor without a newline.
        if self.PERCENT.search(self.pending):
            lines.append(self.pending)
            self.pending = ""
        for line in lines:
            match = self.PERCENT.search(line)
            if not match:
                continue
            percent = int(match.group(1))
            if percent > 100:
                continue
            total = self.TOTAL.search(line)
            if total:
                self.percent = percent
                if int(total.group(2)) == len(self.plan.packages):
                    self.completed = max(self.completed, min(int(total.group(1)), len(self.plan.packages)))
            elif len(self.plan.packages) == 1:
                filename = self.plan.packages[0][0]
                if filename.split("-")[0] in line and ".sig" not in line:
                    self.percent = percent
                    if percent == 100:
                        self.completed = 1

    def snapshot(self):
        result = self.plan.snapshot()
        if self.percent is not None:
            result["download_bytes"] = max(
                result["download_bytes"], result["download_total"] * self.percent // 100,
            )
            result["download_files_done"] = max(result["download_files_done"], self.completed)
            result["download_source"] = "pacman"
        return result


def repo_download_plan(names):
    """Use pacman's read-only dependency plan; never download during preflight."""
    try:
        listing = command("pacman", "-Sp", "--needed", "--print-format",
                          "%n|%v|%s|%l", "--", *names)
        caches_result = command("pacman-conf", "CacheDir")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if listing.returncode or caches_result.returncode:
        return None
    caches = [Path(line) for line in caches_result.stdout.splitlines() if Path(line).is_dir()]
    if not caches:
        return None
    packages = []
    for line in listing.stdout.splitlines():
        columns = line.split("|", 3)
        if len(columns) != 4:
            return None
        _name, _version, size_text, url = columns
        try:
            size = int(size_text)
        except ValueError:
            return None
        if size < 0:
            return None
        if size == 0:  # pacman reports cached packages as zero bytes needed.
            continue
        parsed = urlsplit(url)
        filename = Path(unquote(parsed.path)).name
        if parsed.scheme not in {"https", "http"} or not re.fullmatch(
            r"[a-zA-Z0-9@._+:-]+[.]pkg[.]tar[.](?:zst|xz|gz|bz2|lz4)", filename
        ):
            return None
        packages.append((filename, size))
    return RepoDownloadPlan(packages, caches)


def run_package_command(argv, status_path=None, category="repo", aur=False, selected=()):
    """Run headlessly; count completed selected installs, not unknown downloads."""
    global ACTIVE_CHILD, ACTIVE_STATUS_PATH, ACTIVE_AUR
    progress = PackageProgress(selected)
    phase = "Preparing AUR packages…" if aur else "Waiting for authorization…"
    plan = repo_download_plan(selected) if status_path and selected and category != "aur" else None
    transfer = PacmanTransfer(plan) if plan and plan.total else None
    download_state = transfer.snapshot() if transfer else plan.snapshot() if plan else {}
    if status_path and plan:
        write_status(status_path, "running", phase, progress_done=0,
                     progress_total=len(progress.selected), **download_state)
    with tempfile.TemporaryFile() as output:
        master = slave = None
        if transfer:
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 140, 0, 0))
        try:
            try:
                ACTIVE_CHILD = subprocess.Popen(
                    argv, stdin=subprocess.DEVNULL, stdout=slave if slave is not None else output,
                    stderr=subprocess.STDOUT, start_new_session=aur,
                )
            except OSError:
                if master is not None:
                    os.close(master)
                raise
        finally:
            if slave is not None:
                os.close(slave)
        ACTIVE_STATUS_PATH = status_path
        ACTIVE_AUR = aur
        cursor = 0
        progress_done = 0
        packages_done = 0
        packages_total = 0
        try:
            while True:
                try:
                    code = ACTIVE_CHILD.wait(timeout=0.4)
                except subprocess.TimeoutExpired:
                    code = None
                if master is not None:
                    while select.select([master], [], [], 0)[0]:
                        try:
                            chunk = os.read(master, 65536)
                        except OSError as exc:
                            if exc.errno != errno.EIO:
                                raise
                            chunk = b""
                        if not chunk:
                            os.close(master)
                            master = None
                            break
                        output.write(chunk)
                    output.flush()
                size = os.fstat(output.fileno()).st_size
                while size > cursor:
                    chunk = os.pread(output.fileno(), min(size - cursor, 8192), cursor)
                    if not chunk:
                        break
                    cursor += len(chunk)
                    text = chunk.decode("utf-8", errors="replace")
                    if transfer:
                        transfer.feed(text)
                    next_phase = operation_phase(text, category)
                    next_done = progress.feed(text)
                    new_phase = next_phase or phase
                    new_download = transfer.snapshot() if transfer else plan.snapshot() if plan else {}
                    if status_path and (
                        next_done != progress_done or new_phase != phase
                        or new_download != download_state
                        or progress.transaction_done != packages_done
                        or progress.transaction_total != packages_total
                    ):
                        write_status(status_path, "running", new_phase,
                                     progress_done=next_done, progress_total=len(progress.selected),
                                     packages_done=progress.transaction_done,
                                     packages_total=progress.transaction_total,
                                     **new_download)
                    progress_done = next_done
                    packages_done = progress.transaction_done
                    packages_total = progress.transaction_total
                    phase = new_phase
                    download_state = new_download
                if plan and code is None:
                    new_download = transfer.snapshot() if transfer else plan.snapshot()
                    if new_download != download_state and status_path:
                        write_status(status_path, "running", phase,
                                     progress_done=progress_done, progress_total=len(progress.selected),
                                     packages_done=progress.transaction_done,
                                     packages_total=progress.transaction_total,
                                     **new_download)
                    download_state = new_download
                if code is not None:
                    break
        except Cancelled:
            try:
                ACTIVE_CHILD.wait(timeout=5)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Build did not stop; check package state before retrying") from exc
            raise
        finally:
            ACTIVE_CHILD = None
            ACTIVE_STATUS_PATH = None
            ACTIVE_AUR = False
            if master is not None:
                os.close(master)
        if code:
            size = os.fstat(output.fileno()).st_size
            detail = os.pread(output.fileno(), min(size, 4096), max(0, size - 4096))
            raise RuntimeError(
                detail.decode("utf-8", errors="replace").strip()[-1200:]
                or "Package operation failed or was cancelled"
            )


def on_cancel(_signal, _frame):
    if ACTIVE_CHILD is not None and ACTIVE_CHILD.poll() is None:
        if not ACTIVE_AUR:
            # Stopping pkexec alone can leave its privileged pacman child
            # running with no backend to track it or hold our operation lock.
            if ACTIVE_STATUS_PATH:
                write_status(ACTIVE_STATUS_PATH, "running",
                             "Pacman is running; wait for it to finish before closing.")
            return
        try:
            if os.getpgid(ACTIVE_CHILD.pid) == ACTIVE_CHILD.pid:
                # AUR helpers run in their own session; stop the entire build,
                # including makepkg and any pending pkexec/pacman child.
                os.killpg(ACTIVE_CHILD.pid, signal.SIGTERM)
            else:
                ACTIVE_CHILD.terminate()
        except ProcessLookupError:
            pass
        except PermissionError:
            # pkexec may change credentials/session, making getpgid forbidden.
            # Keep the backend alive and its operation lock held while pacman
            # finishes; never orphan the privileged child or claim cancellation.
            if ACTIVE_STATUS_PATH:
                write_status(ACTIVE_STATUS_PATH, "running",
                             "Cannot cancel privileged pacman; waiting for it to finish…")
            return
    raise Cancelled("Cancellation requested")


def webapp_dir():
    """Create desktop entries in XDG's application directory, not Noctalia state."""
    root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return Path(root) / "applications"


def webapps():
    entries = []
    for path in webapp_dir().glob("apex-webapp-*.desktop"):
        if not WEBAPP_ID.fullmatch(path.name) or path.is_symlink():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if "X-Apex-Managed=true" not in content.splitlines():
            continue
        name = next(
            (line[5:] for line in content.splitlines() if line.startswith("Name=")),
            "",
        )
        if name:
            entries.append({"name": name, "subtitle": path.name})
    return sorted(entries, key=lambda row: row["name"].casefold())


def webapp_exec(url):
    launcher = Path.home() / ".local/bin/nexora-webapp-browser"
    return f'Exec={launcher} "{url.replace("%", "%%")}"'


def migrate_webapps():
    """Update only managed shortcuts, retaining the original for recovery."""
    for path in webapp_dir().glob("apex-webapp-*.desktop"):
        if not WEBAPP_ID.fullmatch(path.name) or path.is_symlink() or not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        if "X-Apex-Managed=true" not in content.splitlines():
            continue
        original = next((line for line in content.splitlines() if line.startswith("Exec=")), "")
        match = (LEGACY_WEBAPP.fullmatch(original) or WEBKIT_WEBAPP.fullmatch(original)
                 or OLD_WEBAPP_BROWSER.fullmatch(original))
        if not match:
            continue
        url = check_url(match.group(1).replace("%%", "%"))
        backup = path.with_suffix(".desktop.browser-backup")
        if not backup.exists():
            with backup.open("x", encoding="utf-8") as saved:
                saved.write(content)
        temp = path.with_suffix(".desktop.tmp")
        temp.write_text(content.replace(original, webapp_exec(url), 1), encoding="utf-8")
        temp.replace(path)


def check_url(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https" or not parsed.hostname
        or parsed.username or parsed.password
        or re.search(r"""[\s"'\\\x00-\x1f]""", url)
    ):
        raise ValueError("Web apps require an HTTPS URL without credentials")
    return url


class IconLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            values = dict(attrs)
            if "icon" in values.get("rel", "").lower().split():
                self.links.append(values.get("href", ""))


def public_https(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        addresses = socket.getaddrinfo(parsed.hostname, None)
        return bool(addresses) and all(
            ipaddress.ip_address(address[4][0]).is_global for address in addresses
        )
    except (OSError, ValueError):
        return False


class PublicHttpsRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        if not public_https(new_url):
            raise ValueError("Favicon redirected to an unsafe URL")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def png_icon(content):
    if len(content) > 5 * 1024 * 1024:
        return None
    try:
        image = Image.open(BytesIO(content))
        image.thumbnail((128, 128))
        output = BytesIO()
        image.convert("RGBA").save(output, format="PNG")
        return output.getvalue()
    except (OSError, ValueError, UnidentifiedImageError):
        return None


def fetch_favicon(url):
    """Read a public site's icon without following links into private networks."""
    if not public_https(url):
        return None
    opener = build_opener(PublicHttpsRedirects())
    headers = {"User-Agent": "Noctalia-WebApp/1.0"}
    candidates = []
    origins = [f"https://{urlsplit(url).netloc}"]
    try:
        with opener.open(Request(url, headers=headers), timeout=5) as response:
            final_url = response.url
            links = IconLinks()
            links.feed(response.read(128 * 1024).decode("utf-8", errors="replace"))
            candidates.extend(urljoin(final_url, href) for href in links.links[:8])
            for key in ("continue", "redirect_uri", "next"):
                for target in parse_qs(urlsplit(final_url).query).get(key, [])[:2]:
                    if public_https(target):
                        origins.append(f"https://{urlsplit(target).netloc}")
            origins.append(f"https://{urlsplit(final_url).netloc}")
    except (OSError, ValueError):
        pass
    for origin in dict.fromkeys(origins):
        candidates.extend((origin + "/favicon.ico", origin + "/apple-touch-icon.png"))
    for candidate in candidates:
        if not public_https(candidate):
            continue
        try:
            with opener.open(Request(candidate, headers=headers), timeout=5) as response:
                content = response.read(512 * 1024 + 1)
            result = png_icon(content)
            if result:
                return result
        except (OSError, ValueError, UnidentifiedImageError):
            continue
    return None


def refresh_managed_icon(entry_id):
    """Upgrade a plugin-created shortcut that still has the generic icon."""
    match = WEBAPP_ID.fullmatch(entry_id)
    if not match:
        raise ValueError("Not a managed web app")
    path = webapp_dir() / entry_id
    if path.is_symlink() or not path.is_file():
        raise ValueError("Web app no longer exists")
    content = path.read_text(encoding="utf-8")
    if "X-Apex-Managed=true" not in content.splitlines():
        raise ValueError("Not a managed web app")
    if "Icon=web-browser" not in content.splitlines():
        return False
    exec_line = next((line for line in content.splitlines() if line.startswith("Exec=")), "")
    exec_match = (WEBAPP_BROWSER.fullmatch(exec_line) or OLD_WEBAPP_BROWSER.fullmatch(exec_line)
                  or LEGACY_WEBAPP.fullmatch(exec_line))
    if not exec_match:
        return False
    icon_data = fetch_favicon(check_url(exec_match.group(1).replace("%%", "%")))
    if not icon_data:
        return False
    icons = path.parent.parent / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    icon = icons / f"apex-webapp-{match.group(1)}.png"
    with icon.open("xb") as output:
        output.write(icon_data)
    temp = path.with_suffix(".desktop.tmp")
    temp.write_text(
        content.replace("Icon=web-browser", f"Icon={icon}", 1),
        encoding="utf-8",
    )
    temp.replace(path)
    return True


def apply(mode, category, name, extra, custom_icon="", status_path=None):
    if category == "web":
        directory = webapp_dir()
        if mode == "remove":
            match = WEBAPP_ID.fullmatch(extra)
            if not match:
                raise ValueError("Not a managed web app")
            path = directory / extra
            if path.is_symlink() or not path.is_file():
                raise ValueError("Web app no longer exists")
            if "X-Apex-Managed=true" not in path.read_text(encoding="utf-8").splitlines():
                raise ValueError("Refusing to remove an unmanaged desktop entry")
            path.unlink()
            icon = directory.parent / "icons" / f"apex-webapp-{match.group(1)}.png"
            if icon.is_file() and not icon.is_symlink():
                icon.unlink()
            return
        if not name or "\n" in name or "\r" in name or len(name) > 80:
            raise ValueError("Invalid web app name")
        url = check_url(extra)
        directory.mkdir(parents=True, exist_ok=True)
        app_id = uuid.uuid4().hex[:16]
        path = directory / f"apex-webapp-{app_id}.desktop"
        icon_name = "web-browser"
        if custom_icon:
            icon_path = Path(custom_icon).expanduser()
            if not icon_path.is_file() or icon_path.stat().st_size > 5 * 1024 * 1024:
                raise ValueError("Custom icon must be an image file smaller than 5 MiB")
            icon_data = png_icon(icon_path.read_bytes())
            if icon_data is None:
                raise ValueError("Could not decode custom icon")
        else:
            icon_data = fetch_favicon(url)
        if icon_data:
            icons = directory.parent / "icons"
            icons.mkdir(parents=True, exist_ok=True)
            icon = icons / f"apex-webapp-{app_id}.png"
            with icon.open("xb") as output:
                output.write(icon_data)
            icon_name = str(icon)
        # Desktop Entry Exec uses its own quoting rules, not shell quoting.
        # Double each percent so URL escapes are not parsed as field codes.
        with path.open("x", encoding="utf-8") as entry:
            entry.write(
                "[Desktop Entry]\nType=Application\n"
                f"Name={name}\n{webapp_exec(url)}\n"
                f"Icon={icon_name}\nTerminal=false\nCategories=Network;WebBrowser;\n"
                "X-Apex-Managed=true\n"
            )
        return
    names = install_targets(name) if mode == "install" and category in {"repo", "aur"} else [name]
    if (mode == "remove" or category not in {"repo", "aur"}) and (
        not NAME.fullmatch(name) or name.startswith("-")
    ):
        raise ValueError("Invalid package name")
    current = installed()
    if mode == "remove":
        if name not in current:
            raise ValueError("Package is not installed")
        # -Rns also removes now-unused dependencies and saved package configs.
        # pacman refuses removal if another installed package still needs it.
        argv = ["pkexec", "pacman", "-Rns", "--noconfirm", "--", name]
    elif category == "aur":
        pending = [target for target in names if target not in current]
        if not pending:
            raise ValueError("Package is already installed")
        # Build as the invoking user. Only pacman calls are elevated by
        # pkexec, which uses the session's graphical polkit agent.
        # No terminal, password pipe, or sudo credential loop is required.
        helper = aur_helper()
        flags = (
            ["--skipreview", "--noupgrademenu", "--nosudoloop"] if helper == "paru"
            else [
                "--answerclean", "None", "--answerdiff", "None",
                "--answeredit", "None", "--answerupgrade", "None",
                "--cleanmenu=false", "--diffmenu=false", "--editmenu=false",
            ]
        )
        if status_path:
            write_status(status_path, "running", "Preparing AUR packages…")
        run_package_command(
            [helper, "-S", "--aur", "--needed", "--noconfirm",
             "--sudo", "pkexec", *flags, "--", *pending],
            status_path, category="aur", aur=True, selected=pending,
        )
        return
    else:
        pending = [target for target in names if target not in current]
        if not pending:
            raise ValueError("Package is already installed")
        argv = ["pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", *pending]
    # A registered graphical polkit agent shows the password dialog.
    # The plugin confirmation panel already asks before the operation.
    if status_path:
        write_status(status_path, "running", "Waiting for authorization…")
    run_package_command(argv, status_path, category=category,
                        selected=pending if mode == "install" else ())


def write_status(path, status, message="", *, progress_done=None, progress_total=None,
                 packages_done=None, packages_total=None,
                 download_bytes=None, download_total=None,
                 download_files_done=None, download_files_total=None, download_source=None):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    data = {"status": status, "message": message, "pid": os.getpid()}
    if progress_done is not None and progress_total:
        data.update(progress_done=progress_done, progress_total=progress_total)
    if packages_done is not None and packages_total:
        data.update(packages_done=packages_done, packages_total=packages_total)
    if download_total is not None:
        data.update(download_bytes=download_bytes, download_total=download_total,
                    download_files_done=download_files_done,
                    download_files_total=download_files_total)
        if download_source:
            data["download_source"] = download_source
    temp.write_text(json.dumps(data), encoding="utf-8")
    temp.replace(target)


def cancel(status_path):
    path = Path(status_path)
    if not path.name.startswith("operation-") or path.suffix != ".json":
        raise ValueError("Invalid operation status path")
    if not path.exists():
        path.with_suffix(".cancel").touch()
        return
    status = json.loads(path.read_text(encoding="utf-8"))
    if status.get("status") != "running":
        return
    pid = status.get("pid")
    if not isinstance(pid, int) or pid <= 0:
        raise ValueError("Invalid operation PID")
    command_line = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    if b"backend.py" not in b" ".join(command_line) or os.fsencode(status_path) not in command_line:
        raise ValueError("Operation process no longer matches")
    os.kill(pid, signal.SIGTERM)


def command(*argv):
    return subprocess.run(
        argv, check=False, capture_output=True, text=True, timeout=18
    )


def installed():
    result = command("pacman", "-Qq")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not list installed packages")
    return set(result.stdout.splitlines())


def installed_apps():
    """Installed packages shipping desktop app launchers, official or AUR."""
    result = command("pacman", "-Ql")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not list installed applications")
    apps = set()
    for line in result.stdout.splitlines():
        package, sep, path = line.partition(" ")
        if sep and path.startswith("/usr/share/applications/") and path.endswith(".desktop"):
            apps.add(package)
    return apps


def installed_foreign_explicit():
    """AUR/foreign packages installed explicitly, including CLI-only packages."""
    result = command("pacman", "-Qqme")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not list installed AUR packages")
    return set(result.stdout.splitlines())


def search(mode, category, term):
    query = term.casefold().strip()
    if category == "web":
        # Never offer another application's or the user's .desktop file for removal.
        return [
            row for row in webapps()
            if mode == "remove" and query in row["name"].casefold()
        ]
    current = installed()
    if mode == "install" and category in {"repo", "aur"} and query.startswith('"'):
        # While a user is still typing the quoted list, keep the search empty.
        if term.count('"') < 4 or term.count('"') % 2:
            return []
        names = install_targets(term)
        if len(names) > 1:
            available = [name for name in names if name not in current]
            return ([{
                "name": " ".join(available),
                "subtitle": f"{len(available)} {category.upper() if category == 'aur' else 'repo'} packages · review and install together",
                "targets": available,
            }] if available else [])
    if category == "tui":
        candidates = [(name, description) for name, description in TUI.items()]
        if mode == "install":
            candidates = [row for row in candidates if row[0] not in current]
        else:
            candidates = [row for row in candidates if row[0] in current]
        return [
            {"name": name, "subtitle": description + " · official repo"}
            for name, description in candidates
            if not query or query in (name + " " + description).casefold()
        ]
    if mode == "remove":
        # Keep desktop apps, plus explicitly installed AUR/foreign packages
        # (many AUR tools have no .desktop entry). Exclude auto dependencies.
        foreign = installed_foreign_explicit() & current
        names = sorted((installed_apps() & current) | foreign)
        return [
            {"name": name, "subtitle": "Installed AUR/foreign package" if name in foreign
             else "Installed package"}
            for name in names
            if query in name.casefold()
        ]
    if category == "repo" and not query:
        result = command("pacman", "-Slq")
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "Could not list repository packages")
        available = set(result.stdout.splitlines()) - current
        return [
            {"name": name, "subtitle": "Official repository · type to search all packages"}
            for name in POPULAR if name in available
        ]
    if len(query) < 2 or not NAME.fullmatch(term):
        return []
    argv = (aur_helper(), "-Ssq", "--aur", term) if category == "aur" else ("pacman", "-Ssq", term)
    result = command(*argv)
    if result.returncode:
        # Package managers return 1 when no search results exist.
        if result.returncode == 1 and not result.stderr.strip():
            return []
        raise RuntimeError(result.stderr.strip() or "Package search failed")
    names = sorted(
        set(result.stdout.splitlines()) - current,
        key=lambda name: (
            name.casefold() != query,
            not name.casefold().startswith(query),
            name.casefold(),
        ),
    )
    return [
        {"name": name, "subtitle": "AUR" if category == "aur" else "Official repository"}
        for name in names[:80]
        if NAME.fullmatch(name)
    ]


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "cancel":
        cancel(sys.argv[2])
        return
    if len(sys.argv) < 5 or sys.argv[1] not in {"search", "apply"}:
        if len(sys.argv) == 4 and sys.argv[1] == "details":
            category, names_text = sys.argv[2:]
            print(json.dumps(package_details(category, install_targets(names_text))))
            return
        raise ValueError("Usage: backend.py {search|apply|details} ...")
    _, action, mode, category, term, *extra = sys.argv
    if mode not in {"install", "remove"} or category not in {"repo", "packages", "aur", "tui", "web"}:
        raise ValueError("Invalid search mode or category")
    if action == "search" and not extra:
        print(json.dumps(search(mode, category, term)))
    elif action == "apply" and len(extra) in {2, 3}:
        other, status_path = extra[:2]
        custom_icon = extra[2] if len(extra) == 3 else ""
        if custom_icon and (mode != "install" or category != "web"):
            raise ValueError("Custom icons are only supported for web apps")
        lock = None
        try:
            signal.signal(signal.SIGTERM, on_cancel)
            lock_path = Path(status_path).with_name("operation.lock")
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            lock = lock_path.open("w")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Another package operation is still running") from exc
            write_status(status_path, "running", "Preparing operation…")
            if Path(status_path).with_suffix(".cancel").exists():
                raise Cancelled("Cancelled before launch")
            apply(mode, category, term, other, custom_icon, status_path)
            write_status(status_path, "done")
        except Cancelled as exc:
            if ACTIVE_CHILD is not None:
                try:
                    ACTIVE_CHILD.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    write_status(status_path, "error", "Process did not stop; check package manager before retrying")
                    return
            write_status(status_path, "cancelled", str(exc))
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            write_status(status_path, "error", str(exc))
            raise
        finally:
            if lock is not None:
                lock.close()
    else:
        raise ValueError("Invalid arguments")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
