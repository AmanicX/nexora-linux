#!/usr/bin/env python3
"""Read-only Nexora Greeter preset browser and isolated test-mode preview."""

import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import tomllib
from urllib.parse import quote, unquote

THEME = Path("/usr/share/sddm/themes/silent")
VIDEO = {"rei", "ken", "silvia"}
DEFAULT = {"default", "default-left", "default-right"}
PRESET_ORDER = ("default", "default-left", "default-right", "rei", "ken", "silvia")
PALETTES = Path.home() / ".local/state/noctalia/community-palettes"
SELECTOR = "/usr/local/libexec/nexora-greeter-select"
SYNC = "/usr/local/bin/nexora-wallpaper-sync"
SETTINGS = Path.home() / ".local/state/noctalia/settings.toml"
HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")
PALETTE_KEYS = (
    "primary",
    "on_primary",
    "secondary",
    "error",
    "surface",
    "on_surface",
    "surface_container",
    "on_surface_variant",
    "outline_variant",
)


def selector_ready():
    """The privileged selector must be installed by root, never run from the plugin."""
    try:
        info = os.stat(SELECTOR, follow_symlinks=False)
        return (stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and not info.st_mode & 0o022 and bool(info.st_mode & 0o111))
    except OSError:
        return False


def presets():
    if not (THEME / "metadata.desktop").is_file():
        raise ValueError("Nexora Greeter (SDDM) is not installed")
    available = []
    for name in PRESET_ORDER:
        path = THEME / "configs" / f"{name}.conf"
        if path.is_file() and not path.is_symlink():
            available.append(name)
    return available


def rows():
    result = []
    for name in presets():
        if name in VIDEO:
            subtitle = "Animated greeter; still frame on desktop and GRUB · Optional shell color match"
        else:
            subtitle = "Uses your synced desktop wallpaper and Nexora Shell theme"
        result.append({
            "name": name,
            "title": name.replace("-", " ").title(),
            "subtitle": subtitle,
        })
    return result


def current_wallpaper():
    """Match the watcher: prefer Nexora Shell's effective wallpaper, then saved state."""
    try:
        result = subprocess.run(
            ["noctalia", "msg", "wallpaper-get"],
            capture_output=True, text=True, timeout=2,
        )
        if result.returncode == 0 and os.path.isfile(result.stdout.strip()):
            return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        settings = tomllib.loads(SETTINGS.read_text(encoding="utf-8"))
        wallpaper = settings.get("wallpaper", {})
        if isinstance(wallpaper, dict):
            for key in ("last", "default"):
                entry = wallpaper.get(key)
                if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                    path = os.path.expanduser(entry["path"])
                    if os.path.isfile(path):
                        return path
    except (OSError, tomllib.TOMLDecodeError):
        pass
    raise ValueError("Current Nexora Shell wallpaper not found; preview was not started")


def _extract_palette(mapping):
    if not isinstance(mapping, dict):
        return None
    result = {}
    for key in PALETTE_KEYS:
        value = mapping.get(key)
        if not isinstance(value, str) or not HEX6.fullmatch(value):
            return None
        result[key] = value
    return result


def current_palette():
    """Resolve the active Nexora Shell palette for previewing Default layouts."""
    try:
        settings = tomllib.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    theme = settings.get("theme", {})
    if not isinstance(theme, dict):
        return None
    mode = "light" if theme.get("mode") == "light" else "dark"
    source = theme.get("source", "community")
    if source == "community":
        name = theme.get("community_palette", "")
        if isinstance(name, str) and name and PALETTES.is_dir():
            for candidate in (PALETTES / f"{quote(name)}.json", PALETTES / f"{name}.json"):
                if candidate.is_file() and not candidate.is_symlink():
                    try:
                        data = json.loads(candidate.read_text(encoding="utf-8"))
                        return _extract_palette(data.get(mode))
                    except (OSError, json.JSONDecodeError):
                        pass
            for file in PALETTES.glob("*.json"):
                if not file.is_symlink() and unquote(file.stem) == name:
                    try:
                        data = json.loads(file.read_text(encoding="utf-8"))
                        return _extract_palette(data.get(mode))
                    except (OSError, json.JSONDecodeError):
                        pass
    elif source == "wallpaper":
        try:
            wp = current_wallpaper()
            scheme = theme.get("wallpaper_scheme", "m3-tonal-spot")
            res = subprocess.run(
                ["noctalia", "theme", wp, "--scheme", str(scheme), f"--{mode}"],
                capture_output=True, text=True, timeout=15,
            )
            if res.returncode == 0:
                data = json.loads(res.stdout)
                return _extract_palette(data.get(mode) if isinstance(data.get(mode), dict) else data)
        except (OSError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired):
            pass
    return None


def apply_palette_to_config(content, palette):
    if not palette:
        return content
    section_rules = {
        "LockScreen": {"background-color": f'"{palette["surface"]}"'},
        "LockScreen.Clock": {"color": f'"{palette["primary"]}"'},
        "LockScreen.Date": {"color": f'"{palette["on_surface"]}"'},
        "LockScreen.Message": {"color": f'"{palette["on_surface"]}"'},
        "LoginScreen": {"background-color": f'"{palette["surface"]}"'},
        "LoginScreen.LoginArea.Avatar": {
            "active-border-size": "2",
            "active-border-color": f'"{palette["primary"]}"',
            "inactive-border-color": f'"{palette["outline_variant"]}"',
        },
        "LoginScreen.LoginArea.Username": {"color": f'"{palette["on_surface"]}"'},
        "LoginScreen.LoginArea.PasswordInput": {
            "content-color": f'"{palette["on_surface"]}"',
            "background-color": f'"{palette["surface_container"]}"',
            "background-opacity": "0.75",
            "border-size": "1",
            "border-color": f'"{palette["primary"]}"',
        },
        "LoginScreen.LoginArea.LoginButton": {
            "background-color": f'"{palette["surface_container"]}"',
            "background-opacity": "0.75",
            "active-background-color": f'"{palette["primary"]}"',
            "active-background-opacity": "0.95",
            "content-color": f'"{palette["on_surface"]}"',
            "active-content-color": f'"{palette["on_primary"]}"',
            "border-size": "1",
            "border-color": f'"{palette["primary"]}"',
        },
        "LoginScreen.LoginArea.Spinner": {"color": f'"{palette["primary"]}"'},
        "LoginScreen.LoginArea.WarningMessage": {
            "normal-color": f'"{palette["on_surface"]}"',
            "warning-color": f'"{palette["secondary"]}"',
            "error-color": f'"{palette["error"]}"',
        },
        "LoginScreen.MenuArea.Popups": {
            "background-color": f'"{palette["surface"]}"',
            "background-opacity": "0.92",
            "active-option-background-color": f'"{palette["primary"]}"',
            "active-option-background-opacity": "0.90",
            "content-color": f'"{palette["on_surface"]}"',
            "active-content-color": f'"{palette["on_primary"]}"',
            "border-size": "2",
            "border-color": f'"{palette["primary"]}"',
        },
        "LoginScreen.MenuArea.Session": {
            "background-color": f'"{palette["surface_container"]}"',
            "content-color": f'"{palette["on_surface"]}"',
            "active-content-color": f'"{palette["primary"]}"',
        },
        "LoginScreen.MenuArea.Layout": {
            "background-color": f'"{palette["surface_container"]}"',
            "content-color": f'"{palette["on_surface"]}"',
            "active-content-color": f'"{palette["primary"]}"',
        },
        "LoginScreen.MenuArea.Keyboard": {
            "background-color": f'"{palette["surface_container"]}"',
            "content-color": f'"{palette["on_surface"]}"',
            "active-content-color": f'"{palette["primary"]}"',
        },
        "LoginScreen.MenuArea.Power": {
            "background-color": f'"{palette["surface_container"]}"',
            "content-color": f'"{palette["on_surface"]}"',
            "active-content-color": f'"{palette["primary"]}"',
        },
        "LoginScreen.VirtualKeyboard": {
            "background-color": f'"{palette["surface"]}"',
            "background-opacity": "0.92",
            "key-content-color": f'"{palette["on_surface"]}"',
            "key-color": f'"{palette["surface_container"]}"',
            "key-opacity": "0.90",
            "key-active-background-color": f'"{palette["primary"]}"',
            "key-active-opacity": "0.95",
            "selection-background-color": f'"{palette["primary"]}"',
            "selection-content-color": f'"{palette["on_primary"]}"',
            "primary-color": f'"{palette["on_primary"]}"',
            "border-size": "2",
            "border-color": f'"{palette["primary"]}"',
        },
        "Tooltips": {
            "content-color": f'"{palette["on_surface"]}"',
            "background-color": f'"{palette["surface"]}"',
            "background-opacity": "0.92",
        },
    }
    current_section = None
    output_lines = []
    for line in content.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current_section = stripped[1:-1].strip()
            output_lines.append(line)
            continue
        rules = section_rules.get(current_section)
        if rules:
            match = re.match(r"^([a-z0-9-]+)(\s*=\s*).*?(\r?\n?)$", line)
            if match and match.group(1) in rules:
                output_lines.append(
                    f"{match.group(1)}{match.group(2)}{rules[match.group(1)]}{match.group(3)}"
                )
                continue
        output_lines.append(line)
    return "".join(output_lines)


def preview_wallpaper(directory, name):
    """Write only inside the isolated preview; never touch the installed theme."""
    from PIL import Image, ImageOps

    source = (THEME / "configs" / f"{name}.conf").read_text(encoding="utf-8")
    source, backgrounds = re.subn(
        r'(?m)^background\s*=.*$', 'background = "nexora-wallpaper.jpg"', source,
    )
    source, colors = re.subn(
        r"(?m)^use-background-color\s*=.*$", "use-background-color = false", source,
    )
    if backgrounds != 2 or colors != 2:
        raise ValueError("Preset does not contain both lock and login backgrounds")
    source = apply_palette_to_config(source, current_palette())
    (directory / "configs").mkdir()
    (directory / "configs" / f"{name}.conf").write_text(source, encoding="utf-8")
    background_dir = directory / "backgrounds"
    background_dir.mkdir()
    for asset in (THEME / "backgrounds").iterdir():
        if asset.name not in ("eva-wallpaper.jpg", "nexora-wallpaper.jpg"):
            (background_dir / asset.name).symlink_to(asset)
    with Image.open(current_wallpaper()) as image:
        if image.width * image.height > 36_000_000:
            raise ValueError("Wallpaper exceeds the 36 megapixel input limit")
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((3840, 2160))
    image.save(background_dir / "nexora-wallpaper.jpg", "JPEG")


def preview(name):
    if name not in presets():
        raise ValueError("Unknown Nexora Greeter preset")
    metadata = (THEME / "metadata.desktop").read_text(encoding="utf-8")
    updated, count = re.subn(
        r"^ConfigFile=.*$", f"ConfigFile=configs/{name}.conf", metadata,
        count=1, flags=re.MULTILINE,
    )
    if count != 1:
        raise ValueError("Nexora Greeter metadata has no ConfigFile")
    directory = Path(tempfile.mkdtemp(prefix="nexora-greeter-preview-"))
    for item in THEME.iterdir():
        if item.name != "metadata.desktop" and (
            name in VIDEO or item.name not in ("configs", "backgrounds")
        ):
            (directory / item.name).symlink_to(item)
    (directory / "metadata.desktop").write_text(updated, encoding="utf-8")
    if name not in VIDEO:
        preview_wallpaper(directory, name)
    subprocess.Popen(
        ["sddm-greeter-qt6", "--test-mode", "--theme", str(directory)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def color(value):
    if isinstance(value, str):
        if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        if re.fullmatch(r"#[0-9a-fA-F]{3}", value):
            return tuple(int(value[i] * 2, 16) for i in (1, 2, 3))
    raise ValueError("Invalid palette color")


def closest_palette(name):
    """Choose among *installed* community palettes for animated presets only."""
    if name not in VIDEO or name not in presets():
        return None
    content = (THEME / "configs" / f"{name}.conf").read_text(encoding="utf-8")
    background = re.search(r'^background-color\s*=\s*"(#[0-9a-fA-F]{3,6})"', content, re.M)
    foreground = re.search(r'^color\s*=\s*"(#[0-9a-fA-F]{3,6})"', content, re.M)
    if not background or not foreground or not PALETTES.is_dir():
        return None
    target = (color(background[1]), color(foreground[1]))
    choices = []
    for file in PALETTES.glob("*.json"):
        if file.is_symlink():
            continue
        try:
            palette = json.loads(file.read_text(encoding="utf-8"))
            colors = palette["light" if name == "silvia" else "dark"]
            candidate = (color(colors["surface"]), color(colors["on_surface"]))
            distance = sum((a - b) ** 2 for left, right in zip(target, candidate)
                           for a, b in zip(left, right))
            choices.append((distance, unquote(file.stem)))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return min(choices)[1] if choices else None


def apply(name, match=False):
    if name not in presets():
        raise ValueError("Unknown Nexora Greeter preset")
    if not selector_ready():
        raise ValueError("Greeter selector is not installed; see README for setup")
    palette = closest_palette(name) if match else None
    if match and not palette:
        raise ValueError("No installed Nexora Shell palette is available for this preset")
    still = THEME / "backgrounds" / f"{name}.png"
    if name in VIDEO and not still.is_file():
        raise ValueError("Animated preset still frame missing")
    # The privileged program accepts a fixed allowlisted name, never a user path.
    subprocess.run(["pkexec", SELECTOR, name], check=True, timeout=120)
    failures = []
    if name in VIDEO:
        try:
            subprocess.run(["noctalia", "msg", "wallpaper-set", str(still)],
                           check=True, timeout=15)
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            failures.append("desktop wallpaper")
    try:
        subprocess.run([SYNC], check=True, timeout=90)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        failures.append("wallpaper/theme/GRUB sync")
    if palette:
        try:
            subprocess.run(["noctalia", "msg", "color-scheme-set", "community", palette],
                           check=True, timeout=15)
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            failures.append("Nexora Shell colors")
    return failures


def main():
    if sys.argv[1:] == ["list"]:
        print(json.dumps(rows()))
    elif len(sys.argv) == 3 and sys.argv[1] == "preview":
        preview(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "palette":
        if sys.argv[2] not in presets():
            raise ValueError("Unknown Nexora Greeter preset")
        print(json.dumps({"palette": closest_palette(sys.argv[2])}))
    else:
        raise ValueError("Usage: backend.py list | preview <preset>")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
