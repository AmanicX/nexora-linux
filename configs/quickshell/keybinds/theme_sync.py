#!/usr/bin/env python3
"""Resolve the active Nexora Shell color palette and write theme.json for the keybind cheatsheet."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib
from urllib.parse import quote, unquote

HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")

NOCTALIA_SETTINGS = Path.home() / ".local/state/noctalia/settings.toml"
NOCTALIA_CONFIG_SETTINGS = Path.home() / ".config/noctalia/settings.toml"
COMMUNITY_PALETTES_DIR = Path.home() / ".local/state/noctalia/community-palettes"
CUSTOM_PALETTES_DIR = Path.home() / ".local/state/noctalia/custom-palettes"
DEFAULT_THEME_OUT = Path.home() / ".config/quickshell/keybinds/theme.json"

CORE_KEYS = (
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

BUILTIN_PALETTES = {
    "Ayu": {
        "dark": {"primary": "#E6B450", "on_primary": "#0B0E14", "secondary": "#AAD94C", "error": "#D95757", "surface": "#0B0E14", "on_surface": "#D1D1C7", "surface_container": "#1e222a", "on_surface_variant": "#8E959E", "outline_variant": "#565B66"},
        "light": {"primary": "#FF8F40", "on_primary": "#F8F9FA", "secondary": "#86B300", "error": "#E65050", "surface": "#F8F9FA", "on_surface": "#42474C", "surface_container": "#E4E6E9", "on_surface_variant": "#6E757C", "outline_variant": "#8A9199"},
    },
    "Catppuccin": {
        "dark": {"primary": "#cba6f7", "on_primary": "#11111b", "secondary": "#fab387", "error": "#f38ba8", "surface": "#1e1e2e", "on_surface": "#cdd6f4", "surface_container": "#313244", "on_surface_variant": "#a3b4eb", "outline_variant": "#4c4f69"},
        "light": {"primary": "#8839ef", "on_primary": "#eff1f5", "secondary": "#fe640b", "error": "#d20f39", "surface": "#eff1f5", "on_surface": "#4c4f69", "surface_container": "#ccd0da", "on_surface_variant": "#6c6f85", "outline_variant": "#a5adcb"},
    },
    "Dracula": {
        "dark": {"primary": "#bd93f9", "on_primary": "#282A36", "secondary": "#ff79c6", "error": "#FF5555", "surface": "#282A36", "on_surface": "#F8F8F2", "surface_container": "#44475A", "on_surface_variant": "#d6d8e0", "outline_variant": "#5a5e77"},
        "light": {"primary": "#8332f4", "on_primary": "#ffffff", "secondary": "#ff1399", "error": "#FF5555", "surface": "#f8f8f2", "on_surface": "#282a36", "surface_container": "#e6e6ea", "on_surface_variant": "#44475a", "outline_variant": "#cacad3"},
    },
    "Eldritch": {
        "dark": {"primary": "#37f499", "on_primary": "#171928", "secondary": "#04d1f9", "error": "#f16c75", "surface": "#212337", "on_surface": "#ebfafa", "surface_container": "#292e42", "on_surface_variant": "#ABB4DA", "outline_variant": "#3b4261"},
        "light": {"primary": "#fb5bb6", "on_primary": "#1e2029", "secondary": "#0ad6ff", "error": "#fb5b66", "surface": "#f0f3f4", "on_surface": "#1e2029", "surface_container": "#d5d9db", "on_surface_variant": "#1e2029", "outline_variant": "#c9cbcd"},
    },
    "Gruvbox": {
        "dark": {"primary": "#b8bb26", "on_primary": "#282828", "secondary": "#fabd2F", "error": "#fb4934", "surface": "#282828", "on_surface": "#fbf1c7", "surface_container": "#3c3836", "on_surface_variant": "#ebdbb2", "outline_variant": "#57514e"},
        "light": {"primary": "#98971a", "on_primary": "#fbf1c7", "secondary": "#d79921", "error": "#cc241d", "surface": "#fbf1c7", "on_surface": "#3c3836", "surface_container": "#ebdbb2", "on_surface_variant": "#7c6f64", "outline_variant": "#bdae93"},
    },
    "Kanagawa": {
        "dark": {"primary": "#76946a", "on_primary": "#1f1f28", "secondary": "#c0a36e", "error": "#c34043", "surface": "#1f1f28", "on_surface": "#c8c093", "surface_container": "#2a2a37", "on_surface_variant": "#717c7c", "outline_variant": "#363646"},
        "light": {"primary": "#6f894e", "on_primary": "#f2ecbc", "secondary": "#77713F", "error": "#c84053", "surface": "#f2ecbc", "on_surface": "#545464", "surface_container": "#e5ddb0", "on_surface_variant": "#8a8980", "outline_variant": "#cfc49c"},
    },
    "Noctalia": {
        "dark": {"primary": "#f7e9a8", "on_primary": "#302c1e", "secondary": "#b3b8ed", "error": "#ed8296", "surface": "#15162e", "on_surface": "#ece9f4", "surface_container": "#20213d", "on_surface_variant": "#a5a7c6", "outline_variant": "#3e4166"},
        "light": {"primary": "#5058b1", "on_primary": "#f0eff7", "secondary": "#555e88", "error": "#a53c59", "surface": "#dcddea", "on_surface": "#292b45", "surface_container": "#cfd2e4", "on_surface_variant": "#414765", "outline_variant": "#a4aac9"},
    },
    "Nord": {
        "dark": {"primary": "#8fbcbb", "on_primary": "#2e3440", "secondary": "#88c0d0", "error": "#bf616a", "surface": "#2e3440", "on_surface": "#eceff4", "surface_container": "#3b4252", "on_surface_variant": "#d8dee9", "outline_variant": "#505a70"},
        "light": {"primary": "#5e81ac", "on_primary": "#eceff4", "secondary": "#64adc2", "error": "#bf616a", "surface": "#eceff4", "on_surface": "#2e3440", "surface_container": "#e5e9f0", "on_surface_variant": "#4c566a", "outline_variant": "#c5cedd"},
    },
    "Rosé Pine": {
        "dark": {"primary": "#ebbcba", "on_primary": "#191724", "secondary": "#9ccfd8", "error": "#eb6f92", "surface": "#191724", "on_surface": "#e0def4", "surface_container": "#26233a", "on_surface_variant": "#908caa", "outline_variant": "#403d52"},
        "light": {"primary": "#d7827e", "on_primary": "#faf4ed", "secondary": "#56949F", "error": "#b4637a", "surface": "#fffaf3", "on_surface": "#575279", "surface_container": "#f2e9e1", "on_surface_variant": "#797593", "outline_variant": "#dfdad9"},
    },
    "Tokyo-Night": {
        "dark": {"primary": "#7aa2f7", "on_primary": "#16161e", "secondary": "#bb9af7", "error": "#f7768e", "surface": "#1a1b26", "on_surface": "#c0caf5", "surface_container": "#24283b", "on_surface_variant": "#9aa5ce", "outline_variant": "#353D57"},
        "light": {"primary": "#2e7de9", "on_primary": "#e1e2e7", "secondary": "#9854f1", "error": "#f52a65", "surface": "#e1e2e7", "on_surface": "#3760bf", "surface_container": "#d0d5e3", "on_surface_variant": "#6172b0", "outline_variant": "#b4b5b9"},
    },
}


def _valid_hex(value):
    return isinstance(value, str) and bool(HEX6.fullmatch(value))


def _hex_to_rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, int(round(c)))) for c in rgb))


def _mix(hex_a, hex_b, weight_b):
    a = _hex_to_rgb(hex_a)
    b = _hex_to_rgb(hex_b)
    return _rgb_to_hex(tuple(a[i] * (1.0 - weight_b) + b[i] * weight_b for i in range(3)))


def _relative_luminance(hex_color):
    def linear(channel):
        s = channel / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def _contrast_fg(bg_hex):
    return "#0b0e14" if _relative_luminance(bg_hex) > 0.36 else "#f8fafc"


def _find_palette_file(directory, name):
    palettes = Path(directory)
    if not name or not palettes.is_dir():
        return None
    for candidate in (palettes / f"{quote(name)}.json", palettes / f"{name}.json"):
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    for file in palettes.glob("*.json"):
        if not file.is_symlink() and unquote(file.stem) == name:
            return file
    return None


def _shell_binary():
    for candidate in (
        Path.home() / ".local/bin/nexora-shell",
        Path("/usr/local/bin/nexora-shell"),
        shutil.which("nexora-shell"),
        shutil.which("noctalia"),
    ):
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


def _read_settings(settings_path=None):
    candidates = [Path(settings_path)] if settings_path else [NOCTALIA_SETTINGS, NOCTALIA_CONFIG_SETTINGS]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                data = tomllib.load(handle)
            if isinstance(data, dict):
                return data
        except (OSError, tomllib.TOMLDecodeError):
            continue
    return {}


def _resolve_wallpaper_path(settings):
    wp_section = settings.get("wallpaper", {})
    if isinstance(wp_section, dict):
        for section_name in ("last", "default"):
            entry = wp_section.get(section_name)
            if isinstance(entry, dict):
                path = entry.get("path")
                if isinstance(path, str) and os.path.isfile(path):
                    return path
        monitors = wp_section.get("monitors")
        if isinstance(monitors, dict):
            for entry in monitors.values():
                if isinstance(entry, dict):
                    path = entry.get("path")
                    if isinstance(path, str) and os.path.isfile(path):
                        return path
    return None


def _normalize_palette(raw, mode, theme_name, source):
    if not isinstance(raw, dict):
        return None
    palette = {}
    for key in CORE_KEYS:
        val = raw.get(key)
        if not _valid_hex(val):
            return None
        palette[key] = val.lower()

    is_light = mode == "light"
    surface = palette["surface"]
    container = palette["surface_container"]
    on_surface = palette["on_surface"]
    primary = palette["primary"]

    # Optional tokens from full community/wallpaper palettes with harmonious tonal fallbacks.
    hover = raw.get("hover") if _valid_hex(raw.get("hover")) else _mix(container, on_surface, 0.12 if not is_light else 0.08)
    container_high = (
        raw.get("surface_container_high")
        if _valid_hex(raw.get("surface_container_high"))
        else _mix(container, on_surface, 0.10 if not is_light else 0.06)
    )
    tertiary = raw.get("tertiary") if _valid_hex(raw.get("tertiary")) else palette["secondary"]

    term_normal = raw.get("terminal", {}).get("normal", {}) if isinstance(raw.get("terminal"), dict) else {}
    success = term_normal.get("green") if _valid_hex(term_normal.get("green")) else ("#15803d" if is_light else "#34d399")
    warning = term_normal.get("yellow") if _valid_hex(term_normal.get("yellow")) else ("#b45309" if is_light else "#fbbf24")

    palette.update({
        "mode": mode,
        "theme_name": theme_name,
        "source": source,
        "tertiary": tertiary.lower(),
        "on_secondary": raw.get("on_secondary").lower() if _valid_hex(raw.get("on_secondary")) else _contrast_fg(palette["secondary"]),
        "on_error": raw.get("on_error").lower() if _valid_hex(raw.get("on_error")) else _contrast_fg(palette["error"]),
        "surface_container_high": container_high.lower(),
        "surface_elevated": _mix(surface, container, 0.55).lower(),
        "hover": hover.lower(),
        "keycap_bg": _mix(container, on_surface, 0.07 if not is_light else 0.03).lower(),
        "keycap_border": _mix(palette["outline_variant"], on_surface, 0.18).lower(),
        "keycap_shadow": _mix(surface, "#000000", 0.55 if not is_light else 0.18).lower(),
        "accent_soft": _mix(surface, primary, 0.16 if not is_light else 0.12).lower(),
        "accent_hover": _mix(primary, "#ffffff" if not is_light else "#000000", 0.14).lower(),
        "success": success.lower(),
        "warning": warning.lower(),
    })
    return palette


def resolve_shell_theme(
    settings_path=None,
    wallpaper_path=None,
    community_dir=None,
    custom_dir=None,
):
    """Resolve the active Nexora Shell palette for all theme sources (community/builtin/wallpaper/custom)."""
    settings = _read_settings(settings_path)
    theme = settings.get("theme", {})
    if not isinstance(theme, dict) or not theme:
        return None

    mode = "light" if theme.get("mode") == "light" else "dark"
    source = str(theme.get("source", "builtin"))

    if source == "community":
        name = str(theme.get("community_palette", ""))
        palette_file = _find_palette_file(community_dir or COMMUNITY_PALETTES_DIR, name)
        if palette_file is not None:
            try:
                data = json.loads(palette_file.read_text(encoding="utf-8"))
                return _normalize_palette(data.get(mode), mode, name, source)
            except (OSError, json.JSONDecodeError):
                return None

    elif source == "custom":
        name = str(theme.get("custom_palette") or theme.get("custom_scheme") or "")
        palette_file = _find_palette_file(custom_dir or CUSTOM_PALETTES_DIR, name)
        if palette_file is not None:
            try:
                data = json.loads(palette_file.read_text(encoding="utf-8"))
                raw = data.get(mode) if isinstance(data.get(mode), dict) else data
                return _normalize_palette(raw, mode, name or "Custom", source)
            except (OSError, json.JSONDecodeError):
                return None

    elif source == "builtin":
        name = str(theme.get("builtin", "Noctalia"))
        if name in BUILTIN_PALETTES:
            return _normalize_palette(BUILTIN_PALETTES[name].get(mode), mode, name, source)

    elif source == "wallpaper":
        wp = wallpaper_path or _resolve_wallpaper_path(settings)
        binary = _shell_binary()
        if wp and os.path.isfile(wp) and binary:
            scheme = str(theme.get("wallpaper_scheme", "m3-tonal-spot"))
            cmd = [binary, "theme", wp, "--scheme", scheme, f"--{mode}"]
            if theme.get("pure_black") is True and mode == "dark":
                cmd.append("--pure-black")
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
                if res.returncode == 0:
                    data = json.loads(res.stdout)
                    raw = data.get(mode) if isinstance(data.get(mode), dict) else data
                    label = f"Wallpaper ({scheme.removeprefix('m3-').replace('-', ' ').title()})"
                    return _normalize_palette(raw, mode, label, source)
            except (OSError, json.JSONDecodeError, subprocess.TimeoutExpired):
                return None

    # Graceful fallback to builtin palette if configured source couldn't be loaded.
    fallback_name = str(theme.get("builtin", "Noctalia"))
    if fallback_name in BUILTIN_PALETTES:
        return _normalize_palette(BUILTIN_PALETTES[fallback_name].get(mode), mode, fallback_name, "builtin")
    return None


def write_theme_json(
    output_path=None,
    settings_path=None,
    wallpaper_path=None,
    community_dir=None,
    custom_dir=None,
):
    """Atomically write theme.json only when the resolved theme changed."""
    palette = resolve_shell_theme(
        settings_path=settings_path,
        wallpaper_path=wallpaper_path,
        community_dir=community_dir,
        custom_dir=custom_dir,
    )
    if not palette:
        return None
    out = Path(output_path) if output_path else DEFAULT_THEME_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(palette, indent=2, sort_keys=True) + "\n"
    try:
        if out.is_file() and out.read_text(encoding="utf-8") == rendered:
            return palette
    except OSError:
        pass
    fd, tmp_name = tempfile.mkstemp(prefix=".theme-", suffix=".json", dir=str(out.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(rendered)
        os.replace(tmp_name, out)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return palette


def main():
    parser = argparse.ArgumentParser(description="Sync Nexora Shell theme colors to keybind cheatsheet.")
    parser.add_argument("--output", default=str(DEFAULT_THEME_OUT))
    parser.add_argument("--settings", default=None)
    parser.add_argument("--wallpaper", default=None)
    args = parser.parse_args()
    result = write_theme_json(
        output_path=args.output,
        settings_path=args.settings,
        wallpaper_path=args.wallpaper,
    )
    if not result:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
