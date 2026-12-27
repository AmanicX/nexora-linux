#!/usr/bin/env python3
"""Wine and standalone Proton (umu-run) discovery, auto-detection, isolated prefixes, and launchers."""

import getpass
import hashlib
import http.client
import json
from io import BytesIO
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from PIL import Image, UnidentifiedImageError

PROTON_HEAVY_SIZE_BYTES = 25 * 1024 * 1024
PROTON_DIR_MARKERS = (
    "unityplayer.dll",
    "unitycrashhandler64.exe",
    "steam_api.dll",
    "steam_api64.dll",
    "eossdk-win64-shipping.dll",
    "eossdk-win32-shipping.dll",
    "d3d11.dll",
    "d3d12.dll",
    "dxgi.dll",
    "vulkan-1.dll",
    "nvapi64.dll",
    "amd_ags_x64.dll",
    "bink2w64.dll",
    "physxcore.dll",
    "physx3_x64.dll",
    "fmod.dll",
    "fmod64.dll",
    "fmodstudio.dll",
    "sdl2.dll",
    "sdl3.dll",
    "xinput1_3.dll",
    "xinput1_4.dll",
    "xaudio2_7.dll",
    "xaudio2_9.dll",
)
PROTON_PE_SIGNATURES = (
    b"d3d11.dll",
    b"d3d12.dll",
    b"dxgi.dll",
    b"vulkan-1.dll",
    b"d3d9.dll",
    b"d3dcompiler_",
    b"xinput1_",
    b"xaudio2_",
    b"unityplayer.dll",
    b"steam_api64.dll",
    b"steam_api.dll",
)


SHARED_USER_DIRS = ("AppData", "Documents", "Saved Games")
SHARED_PUBLIC_DIRS = ("Documents",)


def data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def app_home(legacy=False):
    return data_home() / ("eva-winexe" if legacy else "nexora-winexe")


def managed_entries(query=""):
    """Only list registrations made by this provider, never arbitrary shortcuts."""
    rows = []
    for legacy in (False, True):
        prefix = "eva" if legacy else "nexora"
        for config in app_home(legacy).glob("*.json"):
            identifier = config.stem
            if not re.fullmatch(r"[a-f0-9]{32}", identifier) or config.is_symlink():
                continue
            entry = data_home() / "applications" / f"{prefix}-winexe-{identifier}.desktop"
            if not entry.is_file() or entry.is_symlink():
                continue
            try:
                content = entry.read_text(encoding="utf-8")
                if f"X-{prefix.title()}-Winexe=true" not in content.splitlines():
                    continue
                name = next((line[5:] for line in content.splitlines() if line.startswith("Name=")), "")
                if name and query.casefold() in name.casefold():
                    rows.append({"id": ("legacy:" if legacy else "") + identifier, "name": name})
            except OSError:
                continue
    return sorted(rows, key=lambda row: row["name"].casefold())


def remove(identifier):
    """Remove only our launcher and metadata; retain the EXE and prefix saves."""
    legacy = identifier.startswith("legacy:")
    raw_id = identifier.removeprefix("legacy:")
    if not re.fullmatch(r"[a-f0-9]{32}", raw_id):
        raise ValueError("Invalid app ID")
    prefix = "eva" if legacy else "nexora"
    config = app_home(legacy) / f"{raw_id}.json"
    entry = data_home() / "applications" / f"{prefix}-winexe-{raw_id}.desktop"
    if config.is_symlink() or not config.is_file() or entry.is_symlink() or not entry.is_file():
        raise ValueError("Managed app is missing")
    if f"X-{prefix.title()}-Winexe=true" not in entry.read_text(encoding="utf-8").splitlines():
        raise ValueError("Refusing to remove an unmanaged launcher")
    entry.unlink()
    config.unlink()
    icon = app_home(legacy) / f"{raw_id}.png"
    if icon.is_file() and not icon.is_symlink():
        icon.unlink()


def check_exe(path):
    file = Path(path).expanduser().resolve(strict=True)
    if not file.is_file() or file.suffix.lower() != ".exe":
        raise ValueError("Choose an existing .exe file")
    return file


def detect_wine():
    """Prefer a working user-local runner; system Wine is also supported."""
    candidates = sorted((Path.home() / ".local/opt").glob("wine-*/usr/bin/wine"), reverse=True)
    system = shutil.which("wine")
    if system:
        candidates.append(Path(system))
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            result = subprocess.run(
                [str(candidate), "--version"], capture_output=True, text=True, timeout=8
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0 and result.stdout.strip().startswith("wine-"):
            return str(candidate.resolve())
    return None


def detect_proton():
    """Detect standalone Proton runner via umu-launcher (no Steam required)."""
    umu = shutil.which("umu-run")
    if not umu:
        return None
    candidate = Path(umu).resolve()
    return str(candidate) if candidate.is_file() else None


def detect_proton_path():
    """Use an installed GE-Proton if present, otherwise let umu-run fetch GE-Proton."""
    for compat in (
        data_home() / "Steam/compatibilitytools.d",
        data_home() / "umu/compatibilitytools",
    ):
        if compat.is_dir():
            installed = sorted(compat.glob("GE-Proton*"), reverse=True)
            for entry in installed:
                if entry.is_dir() and (entry / "proton").is_file():
                    return str(entry.resolve())
    return "GE-Proton"


def proton_runtime_status():
    """Check whether umu-run, GE-Proton, and the Steam Linux Runtime are installed locally."""
    has_umu = detect_proton() is not None
    has_proton = detect_proton_path() != "GE-Proton"
    umu_dir = data_home() / "umu"
    has_runtime = False
    if umu_dir.is_dir():
        for entry in umu_dir.glob("steamrt*"):
            if entry.is_dir() and any(
                (entry / marker).is_file()
                for marker in ("run", "_v2-entry-point", ".umu-installed", "VERSIONS.txt")
            ):
                has_runtime = True
                break
    missing = []
    estimated_mb = 0
    if not has_umu:
        missing.append("umu-launcher (system package)")
    if not has_proton:
        missing.append("GE-Proton compatibility layer (~500 MB)")
        estimated_mb += 500
    if not has_runtime:
        missing.append("Steam Linux Runtime (~200 MB)")
        estimated_mb += 200
    return {
        "ready": bool(has_umu and has_proton and has_runtime),
        "has_umu": has_umu,
        "has_proton": has_proton,
        "has_runtime": has_runtime,
        "missing": missing,
        "estimated_mb": estimated_mb,
    }


def _format_eta(seconds):
    if seconds is None or seconds < 0:
        return "estimating…"
    secs = int(round(seconds))
    if secs < 60:
        return f"~{max(1, secs)}s remaining"
    mins, rem = divmod(secs, 60)
    return f"~{mins}m {rem:02d}s remaining"


def _scan_umu_download_bytes():
    """Sum active umu download .parts files in cache and /tmp to estimate live progress."""
    total = 0
    cache_home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    roots = [
        (cache_home / "umu", ("*.parts", "*/*.parts")),
        (Path("/tmp"), ("tmp*/*.parts", "umu-*/*.parts")),
    ]
    for root, patterns in roots:
        if not root.is_dir():
            continue
        for pattern in patterns:
            try:
                for item in root.glob(pattern):
                    if item.is_file():
                        total += item.stat().st_size
            except OSError:
                continue
    return total


def _clear_umu_partial_cache():
    """Remove truncated .parts files in ~/.cache/umu (root and nested tmp dirs)."""
    cache_home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    umu_cache = cache_home / "umu"
    if not umu_cache.is_dir():
        return
    for pattern in ("*.parts", "*/*.parts"):
        for item in umu_cache.glob(pattern):
            try:
                item.unlink()
            except OSError:
                pass


GE_PROTON_LATEST_URL = "https://github.com/GloriousEggroll/proton-ge-custom/releases/latest"
GE_PROTON_DOWNLOAD_BASE = "https://github.com/GloriousEggroll/proton-ge-custom/releases/download"


def _resolve_latest_ge_proton_release():
    """Discover latest GE-Proton tag, tarball URL, and SHA512 without hitting api.github.com."""
    req = urllib.request.Request(
        GE_PROTON_LATEST_URL,
        headers={"User-Agent": "nexora-winexe/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        final_url = resp.geturl()
    match = re.search(r"/releases/tag/(GE-Proton[0-9A-Za-z._-]+)$", final_url)
    if not match:
        raise RuntimeError(f"Could not determine latest GE-Proton release from {final_url}")
    tag = match.group(1)

    machine = platform.machine()
    if machine == "aarch64":
        sum_candidates = (f"{tag}-aarch64.sha512sum", f"{tag}-arm64.sha512sum", f"{tag}.sha512sum")
        foreign_markers = ("-x86_64",)
    else:
        sum_candidates = (f"{tag}.sha512sum", f"{tag}-x86_64.sha512sum")
        foreign_markers = ("-aarch64", "-arm64")

    sum_text = None
    last_err = None
    for sum_name in sum_candidates:
        url = f"{GE_PROTON_DOWNLOAD_BASE}/{tag}/{sum_name}"
        try:
            sum_req = urllib.request.Request(url, headers={"User-Agent": "nexora-winexe/1.0"})
            with urllib.request.urlopen(sum_req, timeout=20) as resp:
                sum_text = resp.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code == 404:
                continue
            raise
    if not sum_text:
        raise RuntimeError(f"Could not download checksum for {tag}: {last_err}")

    for raw_line in sum_text.splitlines():
        parts = raw_line.strip().split()
        if len(parts) < 2:
            continue
        digest, filename = parts[0].lower(), parts[-1].lstrip("*")
        if not re.fullmatch(r"[0-9a-f]{128}", digest):
            continue
        if any(marker in filename for marker in foreign_markers):
            continue
        if filename.endswith((".tar.gz", ".tar.xz")):
            tar_url = f"{GE_PROTON_DOWNLOAD_BASE}/{tag}/{filename}"
            return tag, filename, tar_url, digest

    raise RuntimeError(f"No matching GE-Proton archive found in checksum file for {tag}")


def _sha512_file(path, cancel_event=None):
    digest = hashlib.sha512()
    with Path(path).open("rb") as handle:
        while True:
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("Proton download cancelled (partial progress is kept for resume).")
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def download_ge_proton(on_progress=None, cancel_event=None, max_retries=5, step_prefix="Step 1/2: "):
    """Download, verify, and install latest GE-Proton directly from GitHub releases (no API rate limit)."""
    compat_dir = data_home() / "Steam/compatibilitytools.d"
    compat_dir.mkdir(parents=True, exist_ok=True)
    cache_home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cache_dir = cache_home / "nexora-winexe"
    cache_dir.mkdir(parents=True, exist_ok=True)

    if on_progress:
        on_progress(f"{step_prefix}Checking latest GE-Proton release…", "Contacting github.com…", None)

    tag, tarball, tar_url, expected_sha512 = _resolve_latest_ge_proton_release()
    proton_name = re.sub(r"\.tar\.(gz|xz)$", "", tarball)
    existing_dir = compat_dir / proton_name
    if (existing_dir / "proton").is_file() and (existing_dir / "toolmanifest.vdf").is_file():
        return str(existing_dir.resolve())

    parts_file = cache_dir / f"{tarball}.parts"
    total_attempts = max(1, max_retries)
    start_time = time.monotonic()
    initial_bytes = parts_file.stat().st_size if parts_file.is_file() else 0

    for attempt in range(total_attempts):
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Proton download cancelled (partial progress is kept for resume).")
        existing_size = parts_file.stat().st_size if parts_file.is_file() else 0
        headers = {"User-Agent": "nexora-winexe/1.0"}
        if existing_size > 0:
            headers["Range"] = f"bytes={existing_size}-"

        try:
            req = urllib.request.Request(tar_url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                status = getattr(resp, "status", 200)
                content_len = resp.headers.get("Content-Length")
                content_range = resp.headers.get("Content-Range", "")
                if status == 206:
                    mode = "ab"
                    downloaded = existing_size
                    range_match = re.search(r"/(\d+)$", content_range)
                    if range_match:
                        total_bytes = int(range_match.group(1))
                    elif content_len and content_len.isdigit():
                        total_bytes = existing_size + int(content_len)
                    else:
                        total_bytes = 500 * 1024 * 1024
                else:
                    mode = "wb"
                    downloaded = 0
                    initial_bytes = 0
                    start_time = time.monotonic()
                    total_bytes = int(content_len) if content_len and content_len.isdigit() else 500 * 1024 * 1024

                last_emit = 0.0
                with parts_file.open(mode) as out:
                    while True:
                        if cancel_event and cancel_event.is_set():
                            raise RuntimeError("Proton download cancelled (partial progress is kept for resume).")
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        downloaded += len(chunk)
                        now = time.monotonic()
                        if on_progress and (now - last_emit >= 0.25 or downloaded >= total_bytes):
                            last_emit = now
                            elapsed = max(0.1, now - start_time)
                            delta = max(0, downloaded - initial_bytes)
                            mb_done = downloaded / (1024 * 1024)
                            mb_total = total_bytes / (1024 * 1024)
                            fraction = min(0.99, downloaded / max(1, total_bytes))
                            if delta > 256 * 1024:
                                speed = delta / elapsed
                                remaining = max(0, total_bytes - downloaded) / speed if speed > 0 else None
                                detail = (
                                    f"{mb_done:.1f} / {mb_total:.1f} MB · "
                                    f"{speed / (1024 * 1024):.1f} MB/s · {_format_eta(remaining)}"
                                )
                            else:
                                detail = f"{mb_done:.1f} / {mb_total:.1f} MB · estimating speed…"
                            on_progress(f"{step_prefix}Downloading {tarball}…", detail, fraction)
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and existing_size > 0:
                pass  # Already fully downloaded; verify checksum below.
            elif attempt + 1 < total_attempts:
                if on_progress:
                    on_progress(
                        f"{step_prefix}HTTP {exc.code} — retrying ({attempt + 1}/{total_attempts - 1})…",
                        "Waiting 2s before resuming…",
                        None,
                    )
                if cancel_event and cancel_event.wait(2.0):
                    raise RuntimeError("Proton download cancelled (partial progress is kept for resume).")
                if not cancel_event:
                    time.sleep(2.0)
                continue
            else:
                raise RuntimeError(f"Failed downloading {tarball} (HTTP {exc.code}).") from exc
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as exc:
            if attempt + 1 < total_attempts:
                if on_progress:
                    on_progress(
                        f"{step_prefix}Connection interrupted — resuming ({attempt + 1}/{total_attempts - 1})…",
                        "Waiting 2s before resuming…",
                        None,
                    )
                if cancel_event and cancel_event.wait(2.0):
                    raise RuntimeError("Proton download cancelled (partial progress is kept for resume).")
                if not cancel_event:
                    time.sleep(2.0)
                continue
            raise RuntimeError(
                f"Network interrupted while downloading {tarball}. Progress is saved — click Test-run to resume."
            ) from exc

        if on_progress:
            on_progress(f"{step_prefix}Verifying {tarball} (SHA512)…", "Checking archive integrity…", None)
        actual_sha512 = _sha512_file(parts_file, cancel_event=cancel_event)
        if actual_sha512 == expected_sha512:
            break
        parts_file.unlink(missing_ok=True)
        initial_bytes = 0
        start_time = time.monotonic()
        if attempt + 1 < total_attempts:
            if on_progress:
                on_progress(
                    f"{step_prefix}Checksum mismatch — restarting download cleanly…",
                    "Clearing partial file and retrying…",
                    None,
                )
            continue
        raise RuntimeError(f"SHA512 verification failed for {tarball}.")

    if on_progress:
        on_progress(f"{step_prefix}Extracting {tarball}…", "Unpacking GE-Proton (~20–40 seconds)…", None)

    tmp_extract = Path(tempfile.mkdtemp(prefix=".nexora-ge-", dir=compat_dir))
    try:
        with tarfile.open(parts_file, "r:*") as archive:
            try:
                archive.extractall(path=tmp_extract, filter="tar")
            except TypeError:
                archive.extractall(path=tmp_extract)
        candidates = [
            p for p in tmp_extract.iterdir()
            if p.is_dir() and (p / "proton").is_file() and (p / "toolmanifest.vdf").is_file()
        ]
        if not candidates:
            raise RuntimeError(f"Extracted {tarball} did not contain a valid Proton installation.")
        extracted = candidates[0]
        dest = compat_dir / extracted.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(extracted), str(dest))
    finally:
        shutil.rmtree(tmp_extract, ignore_errors=True)

    parts_file.unlink(missing_ok=True)
    _clear_umu_partial_cache()
    return str(dest.resolve())


def setup_proton_runtime(umu, prefix, on_progress=None, cancel_event=None, max_retries=5):
    """Download GE-Proton (direct from GitHub) and Steam Linux Runtime (via umu-run) with auto-resume."""
    runtime_prefix = runtime_prefix_for(prefix, "proton")
    runtime_prefix.mkdir(parents=True, exist_ok=True)
    sync_shared_data(prefix, runner_kind="proton")

    status_before = proton_runtime_status()
    need_proton = not status_before["has_proton"]
    need_runtime = not status_before["has_runtime"]

    if need_proton:
        step_prefix = "Step 1/2: " if need_runtime else ""
        download_ge_proton(
            on_progress=on_progress,
            cancel_event=cancel_event,
            max_retries=max_retries,
            step_prefix=step_prefix,
        )

    env = proton_env(umu, runtime_prefix)
    env["UMU_LOG"] = "1"
    # UMU_ZENITY must be unset (not "0"): umu_proton.py checks `not os.environ.get("UMU_ZENITY")`.
    env.pop("UMU_ZENITY", None)

    step2_prefix = "Step 2/2: " if need_proton else ""
    total_est_bytes = 200 * 1024 * 1024
    start_time = time.monotonic()
    initial_cached_bytes = _scan_umu_download_bytes()
    total_attempts = max(1, max_retries)
    state_lock = threading.Lock()

    for attempt in range(total_attempts):
        state = {
            "stage": (
                f"{step2_prefix}Setting up Steam Linux Runtime…"
                if attempt == 0 else
                f"{step2_prefix}Resuming Steam Linux Runtime download (retry {attempt}/{total_attempts - 1})…"
            ),
            "phase": "init",  # init | download | verify | extract
            "completed_bytes": 0,
            "last_parts": _scan_umu_download_bytes(),
        }

        def emit():
            if not on_progress:
                return
            with state_lock:
                elapsed = max(0.1, time.monotonic() - start_time)
                parts = _scan_umu_download_bytes()
                if parts < state["last_parts"] and state["last_parts"] > 5 * 1024 * 1024:
                    # Previous archive finished downloading and was moved/extracted.
                    state["completed_bytes"] += state["last_parts"]
                state["last_parts"] = parts
                downloaded = state["completed_bytes"] + parts
                stage_text = state["stage"]
                phase = state["phase"]
            if phase in ("verify", "extract"):
                fraction = None
                detail = f"Elapsed {int(elapsed)}s · Extracting/verifying Steam Linux Runtime…"
            elif downloaded > 1024 * 1024:
                fraction = min(0.95, downloaded / total_est_bytes)
                mb_done = downloaded / (1024 * 1024)
                mb_total = total_est_bytes / (1024 * 1024)
                delta = max(0, downloaded - initial_cached_bytes)
                if delta > 512 * 1024:
                    speed = delta / elapsed
                    remaining = max(0, total_est_bytes - downloaded) / speed if speed > 0 else None
                    speed_mb = speed / (1024 * 1024)
                    detail = f"{mb_done:.0f} / ~{mb_total:.0f} MB · {speed_mb:.1f} MB/s · {_format_eta(remaining)}"
                else:
                    detail = f"{mb_done:.0f} / ~{mb_total:.0f} MB cached · Elapsed {int(elapsed)}s · estimating speed…"
            else:
                fraction = None
                detail = f"Elapsed {int(elapsed)}s · Downloading Steam Linux Runtime (~200 MB)…"
            on_progress(stage_text, detail, fraction)

        emit()
        proc = subprocess.Popen(
            [str(umu), "createprefix"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        output_tail = []
        stop_ticker = threading.Event()

        def stop_proc():
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass

        def ticker():
            while not stop_ticker.wait(0.5):
                if cancel_event and cancel_event.is_set():
                    stop_proc()
                    return
                emit()

        tick_thread = threading.Thread(target=ticker, daemon=True)
        tick_thread.start()
        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if cancel_event and cancel_event.is_set():
                    stop_proc()
                    break
                line = raw_line.strip()
                if not line:
                    continue
                output_tail.append(line)
                if len(output_tail) > 25:
                    output_tail.pop(0)
                low = line.lower()
                with state_lock:
                    if "downloading" in low:
                        state["phase"] = "download"
                        match = re.search(r"downloading\s+(.+)", line, re.IGNORECASE)
                        target = match.group(1).rstrip(".") if match else "Steam Linux Runtime"
                        state["stage"] = f"{step2_prefix}Downloading {target}…"
                    elif "extracting" in low:
                        state["phase"] = "extract"
                        match = re.search(r"extracting\s+(.+)", line, re.IGNORECASE)
                        target = match.group(1).rstrip(".") if match else "Steam Linux Runtime"
                        state["stage"] = f"{step2_prefix}Extracting {target}…"
                    elif "sha512" in low or "sha256" in low or "verifying" in low:
                        state["phase"] = "verify"
                        state["stage"] = f"{step2_prefix}Verifying download integrity…"
                    elif "resuming" in low:
                        state["phase"] = "download"
                        state["stage"] = f"{step2_prefix}Resuming cached download…"
                emit()
            returncode = proc.wait()
        finally:
            stop_ticker.set()
            tick_thread.join(timeout=1.0)

        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Proton download cancelled (partial progress is kept for resume).")
        joined = "\n".join(output_tail)
        joined_low = joined.lower()
        # Per umu_run.py, `umu-run createprefix` / `""` intentionally exits 1 with
        # ShellExecuteEx "File not found" AFTER downloading the runtime & creating the prefix.
        expected_createpfx_exit = (
            returncode == 1
            and proton_runtime_status()["ready"]
            and (
                "shellexecuteex" in joined_low
                or "application could not be started" in joined_low
            )
        )
        if returncode == 0 or expected_createpfx_exit:
            break

        corrupt = any(
            marker in joined_low
            for marker in ("eoferror", "badgzipfile", "readerror", "digest mismatched", "end-of-stream")
        )
        network = any(
            marker in joined_low
            for marker in (
                "network error",
                "incompleteread",
                "readtimeouterror",
                "protocolerror",
                "connectionerror",
                "environment variable not set or is empty: protonpath",
                "returned the status: 5",
                "failed to acquire release assets",
            )
        )
        if (corrupt or network) and attempt + 1 < total_attempts:
            if corrupt:
                _clear_umu_partial_cache()
                if on_progress:
                    on_progress(
                        f"{step2_prefix}Archive was incomplete — clearing cache and retrying…",
                        "Starting fresh download…",
                        None,
                    )
            else:
                if on_progress:
                    on_progress(
                        f"{step2_prefix}Connection dropped — resuming ({attempt + 1}/{total_attempts - 1})…",
                        "Waiting 2s before resuming…",
                        None,
                    )
            if cancel_event:
                if cancel_event.wait(2.0):
                    raise RuntimeError("Proton download cancelled (partial progress is kept for resume).")
            else:
                time.sleep(2.0)
            continue
        if network:
            raise RuntimeError(
                "Network connection dropped while setting up Steam Linux Runtime. Click Test-run to resume."
            )
        if corrupt:
            raise RuntimeError("Downloaded archive was corrupted. Cache cleared — click Test-run to retry.")
        raise RuntimeError("\n".join(output_tail[-3:]) or f"Proton setup failed (exit code {returncode})")

    if on_progress:
        on_progress("Proton runtime ready!", "Download and setup complete.", 1.0)
    sync_shared_data(prefix, runner_kind="proton")
    return detect_proton_path()


def recommend_runner(exe):
    """Auto-detect whether Wine (lightweight) or standalone Proton (DirectX/3D/heavy) fits best."""
    exe = check_exe(exe)
    try:
        size = exe.stat().st_size
    except OSError:
        size = 0

    # 1. Check sibling / parent directory for 3D/game-engine/DirectX markers.
    scan_dirs = [exe.parent]
    if exe.parent.parent != exe.parent:
        scan_dirs.append(exe.parent.parent)
    for directory in scan_dirs:
        try:
            entries = {item.name.lower() for item in directory.iterdir()}
        except OSError:
            continue
        if "engine" in entries and (directory / "Engine/Binaries").is_dir():
            return ("proton", "Unreal Engine app detected — Proton recommended")
        hit = next((marker for marker in PROTON_DIR_MARKERS if marker in entries), None)
        if hit:
            return ("proton", f"DirectX / 3D runtime ({hit}) detected — Proton recommended")

    # 2. Scan first 2 MiB of the PE executable for DirectX / Vulkan / game API imports.
    try:
        with exe.open("rb") as handle:
            chunk = handle.read(2 * 1024 * 1024).lower()
        for sig in PROTON_PE_SIGNATURES:
            if sig in chunk:
                return ("proton", f"Graphics / game API ({sig.decode()}) detected — Proton recommended")
    except OSError:
        pass

    # 3. Large standalone binaries (>= 25 MiB) generally benefit from Proton's runtime & DXVK.
    if size >= PROTON_HEAVY_SIZE_BYTES:
        return ("proton", "Large executable — Proton recommended")

    return ("wine", "Lightweight Windows app — Wine recommended")


def wine_env(wine, prefix):
    wine = Path(wine).resolve(strict=True)
    if not wine.is_file():
        raise ValueError("Wine runner is missing")
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix)
    env["WINEDEBUG"] = "-all"
    # User-local extracted Arch packages need these paths; /usr/bin/wine does not.
    if wine.parent.parent != Path("/usr"):
        root = wine.parent.parent
        dlls = root / "lib/wine"
        server = wine.parent / "wineserver"
        if not dlls.is_dir() or not server.is_file():
            raise ValueError("Incomplete user-local Wine installation")
        env["WINEDLLPATH"] = str(dlls)
        env["WINELOADER"] = str(wine)
        env["WINESERVER"] = str(server)
    return env


def proton_env(umu, prefix, proton_path=None):
    umu = Path(umu).resolve(strict=True)
    if not umu.is_file():
        raise ValueError("Standalone Proton runner (umu-run) is missing")
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix)
    resolved_proton = proton_path
    if resolved_proton and (resolved_proton.startswith("/") or resolved_proton.startswith("~")):
        if not (Path(resolved_proton).expanduser() / "proton").is_file():
            resolved_proton = None
    env["PROTONPATH"] = resolved_proton or detect_proton_path()
    env["GAMEID"] = "0"
    if env.get("UMU_ZENITY") != "1":
        env.pop("UMU_ZENITY", None)
    return env


def is_arch():
    return Path("/etc/arch-release").exists() and shutil.which("pacman") is not None


def install_wine():
    """Called only after the user explicitly approves installation in the popup."""
    if not is_arch() or not shutil.which("pkexec"):
        raise RuntimeError("Automatic Wine installation requires Arch Linux and pkexec")
    result = subprocess.run(
        ["pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", "wine"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip()[-600:] or "Wine installation declined")
    wine = detect_wine()
    if not wine:
        raise RuntimeError("Wine was installed but could not be started")
    return wine


def install_proton():
    """Install umu-launcher (standalone Proton without Steam) after explicit user approval."""
    if not is_arch() or not shutil.which("pkexec"):
        raise RuntimeError("Automatic Proton installation requires Arch Linux and pkexec")
    result = subprocess.run(
        ["pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", "umu-launcher"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip()[-600:] or "Proton installation declined")
    umu = detect_proton()
    if not umu:
        raise RuntimeError("umu-launcher was installed but umu-run could not be found")
    return umu


def find_existing_for_exe(exe):
    """Find an existing managed launcher for this executable so switching runners keeps saves."""
    target = str(check_exe(exe))
    for legacy in (False, True):
        prefix = "eva" if legacy else "nexora"
        for config in app_home(legacy).glob("*.json"):
            identifier = config.stem
            if not re.fullmatch(r"[a-f0-9]{32}", identifier) or config.is_symlink():
                continue
            entry = data_home() / "applications" / f"{prefix}-winexe-{identifier}.desktop"
            if not entry.is_file() or entry.is_symlink():
                continue
            try:
                data = json.loads(config.read_text(encoding="utf-8"))
                if str(Path(data.get("exe", "")).expanduser().resolve()) != target:
                    continue
                content = entry.read_text(encoding="utf-8")
                name = next((line[5:] for line in content.splitlines() if line.startswith("Name=")), "")
                return {
                    "id": identifier,
                    "legacy": legacy,
                    "name": name or suggested_name(target),
                    "runner_kind": data.get("runner_kind", "wine"),
                    "prefix": Path(data["prefix"]),
                }
            except (OSError, ValueError, KeyError):
                continue
    return None


def prefix_for_exe(exe):
    """Return an existing prefix for this .exe or a deterministic per-app prefix root."""
    existing = find_existing_for_exe(exe)
    if existing:
        return existing["prefix"]
    resolved_path = check_exe(exe)
    # Installed programs opened directly must keep the prefix used by setup.
    roots = app_home() / "prefixes"
    try:
        relative = resolved_path.relative_to(roots.resolve())
        if len(relative.parts) >= 4 and re.fullmatch(r"[a-f0-9]{24}", relative.parts[0]):
            if relative.parts[1] == "drive_c" or relative.parts[1:3] == ("proton-prefix", "drive_c"):
                return roots / relative.parts[0]
    except ValueError:
        pass
    resolved = str(resolved_path)
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:24]
    return app_home() / "prefixes" / digest


def runtime_prefix_for(prefix_root, runner_kind="wine"):
    """Keep Wine and Proton system prefixes isolated while sharing user save data."""
    root = Path(prefix_root)
    return root / "proton-prefix" if runner_kind == "proton" else root


def _merge_tree_safe(src, dst):
    """Safely merge src directory into dst without losing newer files."""
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        target = dst / item.name
        if item.is_symlink():
            if not target.exists() and not target.is_symlink():
                target.symlink_to(os.readlink(item))
            item.unlink()
        elif item.is_dir():
            _merge_tree_safe(item, target)
            try:
                item.rmdir()
            except OSError:
                pass
        else:
            if not target.exists():
                shutil.move(str(item), str(target))
            else:
                try:
                    if item.stat().st_mtime > target.stat().st_mtime:
                        shutil.move(str(item), str(target))
                    else:
                        item.unlink()
                except OSError:
                    pass


def _link_shared_dir(slot, shared_target):
    """Link a prefix user directory to the shared-data folder, migrating any existing files first."""
    shared_target.mkdir(parents=True, exist_ok=True)
    slot.parent.mkdir(parents=True, exist_ok=True)
    if slot.is_symlink():
        try:
            if slot.resolve() == shared_target.resolve():
                return
        except OSError:
            pass
        slot.unlink()
    elif slot.is_dir():
        _merge_tree_safe(slot, shared_target)
        shutil.rmtree(slot, ignore_errors=True)
    elif slot.exists():
        return
    slot.symlink_to(shared_target)


def sync_shared_data(prefix_root, runner_kind="wine"):
    """Share AppData, Documents, Saved Games, and Public Documents safely between Wine and Proton."""
    root = Path(prefix_root)
    shared = root / "shared-data"
    linux_user = os.environ.get("USER") or getpass.getuser() or "user"
    wine_root = runtime_prefix_for(root, "wine")
    proton_root = runtime_prefix_for(root, "proton")

    def link_profile(rt_prefix, win_user):
        user_dir = rt_prefix / "drive_c/users" / win_user
        for folder in SHARED_USER_DIRS:
            _link_shared_dir(user_dir / folder, shared / folder)
        pub_dir = rt_prefix / "drive_c/users/Public"
        for folder in SHARED_PUBLIC_DIRS:
            _link_shared_dir(pub_dir / folder, shared / "Public" / folder)

    # Migrate any pre-existing Wine or Proton profile data into shared-data first.
    if (wine_root / "drive_c/users" / linux_user).exists():
        link_profile(wine_root, linux_user)
    if (proton_root / "drive_c/users/steamuser").exists():
        link_profile(proton_root, "steamuser")

    # Ensure the active runner's profile is linked to shared-data.
    if runner_kind == "proton":
        link_profile(proton_root, "steamuser")
    else:
        link_profile(wine_root, linux_user)
    return shared


def prepare_prefix(runner, prefix, runner_kind="wine"):
    prefix = Path(prefix)
    runtime_prefix = runtime_prefix_for(prefix, runner_kind)
    runtime_prefix.parent.mkdir(parents=True, exist_ok=True)
    if runner_kind == "proton":
        proton_env(runner, runtime_prefix)
        runtime_prefix.mkdir(parents=True, exist_ok=True)
        sync_shared_data(prefix, runner_kind="proton")
        return
    wineboot = Path(runner).parent / "wineboot"
    if not wineboot.is_file():
        raise RuntimeError("Wine installation has no wineboot")
    result = subprocess.run(
        [str(wineboot), "--init"], env=wine_env(runner, runtime_prefix),
        capture_output=True, text=True, timeout=180,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip()[-600:] or "Wine prefix setup failed")
    sync_shared_data(prefix, runner_kind="wine")


def start_exe(runner, prefix, exe, runner_kind="wine", proton_path=None):
    exe = check_exe(exe)
    runtime_prefix = runtime_prefix_for(prefix, runner_kind)
    sync_shared_data(prefix, runner_kind=runner_kind)
    if runner_kind == "proton":
        env = proton_env(runner, runtime_prefix, proton_path=proton_path)
    elif runner_kind == "wine":
        env = wine_env(runner, runtime_prefix)
    else:
        raise ValueError(f"Unsupported runner kind: {runner_kind}")
    process = subprocess.Popen(
        [str(runner), str(exe)],
        cwd=str(exe.parent), env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return process


def suggested_name(exe):
    return re.sub(r"[_-]+", " ", Path(exe).stem).strip() or "Windows app"

INSTALLER_NAME = re.compile(r"(?:setup|install(?:er)?|unins|update|patch)", re.I)
IGNORED_APP_NAME = re.compile(r"(?:unins|setup|install(?:er)?|update|crash|helper|service)", re.I)
ICON_ID = re.compile(r"(?:simple-icons|lucide):[a-z0-9-]{1,80}\Z")


class IconifyNoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        raise ValueError("Icon service redirected unexpectedly")


def iconify_request(url, limit):
    opener = urllib.request.build_opener(IconifyNoRedirect)
    with opener.open(urllib.request.Request(url, headers={
        "User-Agent": "Nexora-Windows-Icons/1.0",
    }), timeout=8) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Icon service returned too much data")
    return data


def is_installer(exe):
    return bool(INSTALLER_NAME.search(Path(exe).stem))


def installed_executables(prefix):
    """Snapshot plausible apps in this prefix; never follow links or scan Z:."""
    drive = Path(prefix) / "proton-prefix/drive_c"
    if not drive.is_dir():
        drive = Path(prefix) / "drive_c"
    roots = [drive / folder for folder in ("Program Files", "Program Files (x86)", "Games")]
    users = drive / "users"
    if users.is_dir() and not users.is_symlink():
        for user in list(users.iterdir())[:32]:
            if user.is_dir() and not user.is_symlink():
                roots.append(user / "AppData/Local/Programs")
    found = {}
    inspected = 0
    for root in roots:
        if not root.is_dir() or root.is_symlink():
            continue
        for directory, dirs, files in os.walk(root, followlinks=False):
            relative_depth = len(Path(directory).relative_to(root).parts)
            dirs[:] = [name for name in dirs if not (Path(directory) / name).is_symlink()][:80] if relative_depth < 8 else []
            for name in files:
                inspected += 1
                if inspected > 10000:
                    return found
                if not name.lower().endswith(".exe") or IGNORED_APP_NAME.search(name):
                    continue
                candidate = Path(directory) / name
                try:
                    if candidate.is_symlink() or not candidate.is_file():
                        continue
                    info = candidate.stat()
                    found[str(candidate)] = (info.st_ino, info.st_size, info.st_mtime_ns)
                except OSError:
                    continue
    return found


def installed_candidates(prefix, before):
    after = installed_executables(prefix)
    return sorted(
        (Path(name) for name, fingerprint in after.items()
         if before.get(name) != fingerprint),
        key=lambda path: (len(path.parts), path.name.casefold()),
    )[:40]


def direct_state_path(exe):
    target = check_exe(exe)
    digest = hashlib.sha256(os.fsencode(str(target))).hexdigest()
    return app_home() / "direct" / f"{digest}.json"


def direct_choice(exe):
    target = check_exe(exe)
    path = direct_state_path(target)
    if not path.is_file() or path.is_symlink():
        return None
    try:
        choice = json.loads(path.read_text(encoding="utf-8"))
        info = target.stat()
        if (choice["exe"] != str(target)
                or choice["fingerprint"] != [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]
                or choice["runner_kind"] not in ("wine", "proton")):
            return None
        # Choices written by v3.2.0 did not have prompt preferences.
        choice.setdefault("ask_shortcut", True)
        choice.setdefault("default_runner", False)
        if not isinstance(choice["ask_shortcut"], bool) or not isinstance(choice["default_runner"], bool):
            return None
        return choice
    except (OSError, KeyError, ValueError, TypeError):
        return None


def remember_direct_choice(exe, kind, *, ask_shortcut=True, default_runner=False):
    target = check_exe(exe)
    if kind not in ("wine", "proton"):
        raise ValueError("Choose Wine or Proton")
    if not isinstance(ask_shortcut, bool) or not isinstance(default_runner, bool):
        raise ValueError("Invalid opening preferences")
    info = target.stat()
    path = direct_state_path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("Refusing to replace a linked choice file")
    payload = {
        "exe": str(target), "runner_kind": kind,
        "ask_shortcut": ask_shortcut, "default_runner": default_runner,
        "fingerprint": [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns],
    }
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".direct-", delete=False) as file:
        temp = Path(file.name)
        file.write(json.dumps(payload))
    try:
        temp.chmod(0o600)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def open_known_exe(exe):
    """Launch directly when a runner choice is not due; return 'offer' for a shortcut prompt."""
    choice = direct_choice(exe)
    if not choice:
        return False
    if not choice["default_runner"] and detect_wine() and detect_proton():
        return False
    kind = choice["runner_kind"]
    runner = detect_proton() if kind == "proton" else detect_wine()
    if not runner or (kind == "proton" and not proton_runtime_status()["ready"]):
        return False
    start_exe(runner, prefix_for_exe(exe), exe, runner_kind=kind)
    return "offer" if choice["ask_shortcut"] and not find_existing_for_exe(exe) else True


def search_icons(query):
    """Search Iconify's Simple Icons (logos) and Lucide (generic) collections."""
    query = query.strip()
    if not 2 <= len(query) <= 60 or any(ord(char) < 32 for char in query):
        raise ValueError("Enter 2–60 characters to search for an icon")
    url = "https://api.iconify.design/search?" + urllib.parse.urlencode({
        "query": query, "prefixes": "simple-icons,lucide", "limit": 32,
    })
    data = iconify_request(url, 128 * 1024)
    icons = json.loads(data).get("icons", [])
    if not isinstance(icons, list):
        raise ValueError("Invalid icon search response")
    return [icon for icon in icons[:32] if isinstance(icon, str) and ICON_ID.fullmatch(icon)]


def fetch_icon(icon_id):
    """Save a user-chosen Iconify SVG as a small local PNG for the launcher."""
    if not isinstance(icon_id, str) or not ICON_ID.fullmatch(icon_id):
        raise ValueError("Choose a listed icon")
    if not shutil.which("rsvg-convert"):
        raise RuntimeError("Install librsvg to use online icons, or choose a local PNG")
    prefix, name = icon_id.split(":")
    url = f"https://api.iconify.design/{prefix}/{name}.svg?color=%237FC8FF"
    svg = iconify_request(url, 64 * 1024)
    if not svg.lstrip().startswith(b"<svg"):
        raise ValueError("Icon service returned an invalid SVG")
    result = subprocess.run(
        ["rsvg-convert", "--format=png", "--width=128", "--height=128"],
        input=svg, capture_output=True, timeout=8,
    )
    if (result.returncode or len(result.stdout) > 1024 * 1024
            or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n")):
        raise RuntimeError("Could not render the selected icon")
    with Image.open(BytesIO(result.stdout)) as image:
        image.verify()
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "nexora-winexe/icons"
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{prefix}-{name}.png"
    path.write_bytes(result.stdout)
    return path


def extract_icon(exe):
    """Optional resource extraction; fail closed to a generic icon."""
    wrestool = shutil.which("wrestool")
    if not wrestool:
        return None
    try:
        groups = subprocess.run(
            [wrestool, "-x", "-t", "14", str(exe)],
            capture_output=True, timeout=10,
        )
        if groups.returncode or not groups.stdout or len(groups.stdout) > 5 * 1024 * 1024:
            return None
        image = Image.open(BytesIO(groups.stdout))
        image.thumbnail((128, 128))
        output = BytesIO()
        image.convert("RGBA").save(output, format="PNG")
        return output.getvalue()
    except (OSError, ValueError, UnidentifiedImageError, subprocess.TimeoutExpired):
        pass
    return None


def desktop_quote(value):
    # Desktop Entry Exec strings are not shell commands. Escape field codes,
    # quoted-string metacharacters and backslashes per the spec.
    value = str(value).replace("%", "%%")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$") + '"'


def save(exe, runner, prefix, name, custom_icon="", runner_kind="wine", existing_id=None,
         use_generic_icon=False):
    exe = check_exe(exe)
    if runner_kind not in ("wine", "proton"):
        raise ValueError("Unsupported runner kind")
    if not name.strip() or len(name) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError("Enter a name (maximum 80 characters, one line)")
    runtime_prefix = runtime_prefix_for(prefix, runner_kind)
    if runner_kind == "proton":
        proton_env(runner, runtime_prefix)
    else:
        wine_env(runner, runtime_prefix)  # validate before creating files
    root = app_home()
    apps = data_home() / "applications"
    apps.mkdir(parents=True, exist_ok=True)
    root.mkdir(parents=True, exist_ok=True)
    if existing_id and re.fullmatch(r"[a-f0-9]{32}", existing_id):
        identifier = existing_id
    else:
        identifier = uuid.uuid4().hex
    icon = "application-x-executable"
    icon_bytes = None
    if custom_icon:
        image = Path(custom_icon).expanduser()
        if not image.is_file() or image.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("Choose an image smaller than 5 MiB")
        # GTK/desktop icon loaders support PNG; constrain custom inputs to PNG.
        icon_bytes = image.read_bytes()
        if not icon_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Choose a PNG icon")
    elif not use_generic_icon:
        icon_bytes = extract_icon(exe)
    config = root / f"{identifier}.json"
    entry = apps / f"nexora-winexe-{identifier}.desktop"
    helper = root / "backend.py"
    updating = config.exists()
    existing_icon = root / f"{identifier}.png"
    try:
        if icon_bytes:
            existing_icon.write_bytes(icon_bytes)
            icon = str(existing_icon)
        elif use_generic_icon and existing_icon.is_file() and not existing_icon.is_symlink():
            existing_icon.unlink()
        elif updating and existing_icon.is_file():
            icon = str(existing_icon)
        # Keep the helper independent of Noctalia's installation path and up to date.
        if Path(__file__).resolve() != helper.resolve():
            shutil.copyfile(__file__, helper)
        payload = {
            "exe": str(exe),
            "wine": str(Path(runner).resolve()),
            "runner": str(Path(runner).resolve()),
            "runner_kind": runner_kind,
            "prefix": str(Path(prefix).resolve()),
        }
        if runner_kind == "proton":
            payload["proton_path"] = detect_proton_path()
        config.write_text(json.dumps(payload), encoding="utf-8")
        config.chmod(0o600)
        entry.write_text(
            "[Desktop Entry]\nType=Application\n"
            f"Name={name.strip()}\n"
            f"Exec={desktop_quote(sys.executable)} {desktop_quote(helper)} --launch {identifier}\n"
            f"Icon={icon}\nTerminal=false\nCategories=Utility;\n"
            "X-Nexora-Winexe=true\n",
            encoding="utf-8",
        )
    except Exception:
        if not updating:
            config.unlink(missing_ok=True)
            entry.unlink(missing_ok=True)
            if icon_bytes:
                existing_icon.unlink(missing_ok=True)
        raise
    return entry


def launch(identifier):
    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise ValueError("Invalid app ID")
    config = json.loads((app_home() / f"{identifier}.json").read_text(encoding="utf-8"))
    runner_kind = config.get("runner_kind", "wine")
    runner = config.get("runner") or config["wine"]
    start_exe(runner, config["prefix"], config["exe"], runner_kind=runner_kind, proton_path=config.get("proton_path"))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--list":
        print(json.dumps(managed_entries(sys.argv[2])))
    elif len(sys.argv) == 3 and sys.argv[1] == "--launch":
        try:
            launch(sys.argv[2])
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
    elif len(sys.argv) == 2 and sys.argv[1] == "--setup-proton":
        try:
            umu = detect_proton()
            if not umu:
                raise RuntimeError("umu-run not found. Install umu-launcher first.")
            status = proton_runtime_status()
            if status["ready"]:
                print("Standalone Proton runtime is already installed.")
                sys.exit(0)
            last_line = [""]

            def cli_progress(stage, detail, fraction):
                pct = f"{int(round(fraction * 100)):3d}% " if fraction is not None else ""
                line = f"  {pct}{stage} ({detail})"
                if line != last_line[0]:
                    print(line, flush=True)
                    last_line[0] = line

            bootstrap = app_home() / "prefixes/.bootstrap"
            try:
                setup_proton_runtime(umu, bootstrap, on_progress=cli_progress)
            finally:
                shutil.rmtree(bootstrap, ignore_errors=True)
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
