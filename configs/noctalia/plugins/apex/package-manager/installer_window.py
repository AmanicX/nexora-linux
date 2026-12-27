#!/usr/bin/env python3
"""Movable GTK confirmation and progress window for launcher operations."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

BACKEND = str(Path(__file__).with_name("backend.py"))
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")
GTK_PALETTE = re.compile(
    r"@define-color\s+(accent_bg_color|accent_fg_color|window_bg_color|window_fg_color)"
    r"\s+(#[0-9a-fA-F]{6})\s*;"
)


def format_names(names):
    return "\n".join(names)


def format_size(size):
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def format_package_sizes(details):
    rows = []
    for item in details:
        rows.append(item["name"])
        sizes = []
        if item.get("download"):
            sizes.append("Archive " + item["download"])
        if item.get("installed_size"):
            sizes.append("Disk " + item["installed_size"])
        rows.append("  " + (" · ".join(sizes) if sizes else "Size unavailable"))
    rows.append("Selected apps only; dependencies may use more space.")
    return "\n".join(rows)


def gtk_theme_colors(path):
    """Read Nexora's generated GTK palette when it changes while a popup is open."""
    try:
        colors = dict(GTK_PALETTE.findall(path.read_text(encoding="utf-8")))
    except OSError:
        return None
    if len(colors) != 4:
        return None
    return (
        colors["accent_bg_color"], colors["window_bg_color"],
        colors["window_fg_color"], colors["accent_fg_color"],
    )


def installer_css(accent, surface, foreground, on_primary):
    accent, surface, foreground, on_primary = (
        color if isinstance(color, str) and HEX_COLOR.fullmatch(color) else fallback
        for color, fallback in zip(
            (accent, surface, foreground, on_primary),
            ("#7FC8FF", "#0B0E13", "#FFFFFF", "#000000"),
        )
    )
    track = "#" + "".join(
        f"{round(int(surface[i:i + 2], 16) * 0.82 + int(accent[i:i + 2], 16) * 0.18):02x}"
        for i in (1, 3, 5)
    )
    return (
        f"window.apex-installer, window.apex-installer.background {{"
        f" background-color: {surface}; color: {foreground};"
        " border: none; box-shadow: none; }"
        f"window.apex-installer headerbar {{"
        f" background-color: {surface}; color: {foreground};"
        " border: none; box-shadow: none; }"
        f"window.apex-installer > box {{ background-color: {surface}; }}"
        ".apex-installer .heading { font-size: 22px; font-weight: 700; }"
        ".apex-installer scrolledwindow.package-list,"
        ".apex-installer scrolledwindow.package-list viewport {"
        " background-color: transparent; border: none; box-shadow: none; }"
        ".apex-installer .progress-count { font-weight: 600; }"
        f".apex-installer button.suggested-action {{"
        f" background-color: {accent}; color: {on_primary}; border: none; }}"
        f".apex-installer progressbar progress {{ background-color: {accent};"
        f" border-radius: 6px; min-height: 6px; }}"
        f".apex-installer progressbar trough {{ background-color: {track};"
        " min-height: 6px; border-radius: 6px; }"
    )


class Installer:
    def __init__(self, application, selection, data_dir, changes_enabled,
                 accent, surface, foreground, on_primary):
        self.application = application
        self.selection = selection
        self.data_dir = Path(data_dir)
        self.changes_enabled = changes_enabled
        self.status_path = None
        self.running = False
        self.cancelling = False
        self.action = "Remove" if selection["mode"] == "remove" else "Install"
        self.names = selection.get("targets") or [selection["name"]]
        self.completed = False
        self.progress_determinate = False
        self.progress_total = len(self.names)
        self.package_steps_known = False
        self.download_determinate = False
        self.download_known = False
        self.download_has_transfer = False

        self.window = Gtk.ApplicationWindow(application=application)
        application.hold()
        self.window.connect("destroy", lambda *_: application.release())
        self.window.set_title(f"{self.action} {selection['name'] or 'web app'}")
        # Nexora Shell's secure PolkitPanel requests 480 logical pixels.
        self.window.set_default_size(480, 320)
        self.window.set_resizable(True)
        self.window.add_css_class("apex-installer")
        header = Gtk.HeaderBar()
        header.set_title_widget(Gtk.Label(label=f"{self.action} · {selection['category']}"))
        self.window.set_titlebar(header)
        self.window.connect("close-request", self.on_close)

        self.css_provider = Gtk.CssProvider()
        self.apply_theme(accent, surface, foreground, on_primary)
        Gtk.StyleContext.add_provider_for_display(
            self.window.get_display(), self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
        config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.theme_file = config_home / "gtk-4.0" / "noctalia.css"
        self.theme_monitor = None
        if self.theme_file.parent.is_dir():
            try:
                self.theme_monitor = Gio.File.new_for_path(
                    str(self.theme_file.parent)
                ).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            except GLib.Error:
                pass
            else:
                self.theme_monitor.connect("changed", self.on_theme_changed)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(22)
        box.set_margin_bottom(22)
        box.set_margin_start(24)
        box.set_margin_end(24)
        self.window.set_child(box)

        self.title = Gtk.Label(
            label=(f"{len(self.names)} packages" if len(self.names) > 1
                   else selection["name"] or "New web app"),
            xalign=0, wrap=True,
        )
        self.title.add_css_class("heading")
        box.append(self.title)
        subtitle = Gtk.Label(label=selection["subtitle"] or "Web app", xalign=0, wrap=True)
        subtitle.add_css_class("dim-label")
        box.append(subtitle)

        self.details = Gtk.Label(label=format_names(self.names), xalign=0, wrap=True)
        if selection["category"] in {"repo", "aur"} and selection["mode"] == "install":
            if len(self.names) > (3 if selection["category"] == "repo" else 6):
                details_scroll = Gtk.ScrolledWindow()
                details_scroll.add_css_class("package-list")
                details_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                details_scroll.set_min_content_height(144)
                details_scroll.set_max_content_height(144)
                details_scroll.set_child(self.details)
                box.append(details_scroll)
            else:
                box.append(self.details)
            if selection["category"] == "repo":
                threading.Thread(target=self.load_repo_sizes, daemon=True).start()
            else:
                self.details.set_label(
                    format_names(self.names) + "\nAUR download and disk sizes are unknown until build."
                )

        self.name = None
        self.url = None
        self.custom_icon = None
        if selection["category"] == "web" and selection["mode"] == "install":
            self.name = Gtk.Entry(placeholder_text="Web app name")
            self.url = Gtk.Entry(placeholder_text="https://example.com")
            self.custom_icon = Gtk.Entry(placeholder_text="Custom icon file (optional)")
            icon_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            icon_row.append(self.custom_icon)
            self.custom_icon.set_hexpand(True)
            browse = Gtk.Button(label="Browse…")
            browse.connect("clicked", self.browse_icon)
            icon_row.append(browse)
            box.append(self.name)
            box.append(self.url)
            box.append(icon_row)
            self.name.connect("activate", lambda *_: self.url.grab_focus())
            self.url.connect("activate", self.confirm)
        if selection["mode"] == "remove" and selection["category"] != "web":
            warning = Gtk.Label(
                label="Removes unused dependencies and saved package config files (-Rns).",
                xalign=0, wrap=True,
            )
            warning.add_css_class("dim-label")
            box.append(warning)
        if selection["category"] == "aur" and selection["mode"] == "install":
            warning = Gtk.Label(
                label="AUR build scripts are untrusted. PKGBUILD review and confirmation prompts will be skipped.",
                xalign=0, wrap=True,
            )
            box.append(warning)

        self.status = Gtk.Label(
            label="" if changes_enabled else "Safe preview: changes are disabled.",
            xalign=0, wrap=True,
        )
        box.append(self.status)
        self.download_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.append(self.download_row)
        self.download_label = Gtk.Label(label="", xalign=0, wrap=True)
        self.download_label.set_hexpand(True)
        self.download_row.append(self.download_label)
        self.download_percent = Gtk.Label(label="", xalign=1)
        self.download_row.append(self.download_percent)
        self.download_row.set_visible(False)
        self.download_bar = Gtk.ProgressBar()
        self.download_bar.set_visible(False)
        box.append(self.download_bar)
        progress_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.append(progress_row)
        self.count_label = Gtk.Label(label="", xalign=0)
        self.count_label.add_css_class("progress-count")
        self.count_label.set_hexpand(True)
        progress_row.append(self.count_label)
        self.percent_label = Gtk.Label(label="", xalign=1)
        progress_row.append(self.percent_label)
        progress_row.set_visible(False)
        self.progress_row = progress_row
        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(False)
        self.progress.set_visible(False)
        box.append(self.progress)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_halign(Gtk.Align.END)
        box.append(buttons)
        self.cancel_button = Gtk.Button(label="Cancel")
        self.cancel_button.connect("clicked", self.cancel)
        buttons.append(self.cancel_button)
        self.confirm_button = Gtk.Button(label=self.action)
        self.confirm_button.add_css_class("suggested-action")
        self.confirm_button.set_sensitive(changes_enabled)
        self.confirm_button.connect("clicked", self.confirm)
        buttons.append(self.confirm_button)
        self.window.set_default_widget(self.confirm_button)
        # Capture Enter before a focused Cancel button can activate itself.
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key_pressed)
        self.window.add_controller(keys)
        self.window.present()
        if self.name:
            self.name.grab_focus()
        else:
            self.confirm_button.grab_focus()

    def load_repo_sizes(self):
        try:
            result = subprocess.run(
                [sys.executable, BACKEND, "details", "repo", " ".join(self.names)],
                capture_output=True, text=True, timeout=25, check=True,
            )
            details = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            details = [{"name": name} for name in self.names]
        GLib.idle_add(self.render_repo_sizes, details)

    def render_repo_sizes(self, details):
        self.details.set_label(format_package_sizes(details))
        return False

    def apply_theme(self, accent, surface, foreground, on_primary):
        self.css_provider.load_from_data(
            installer_css(accent, surface, foreground, on_primary)
        )

    def on_theme_changed(self, _monitor, file, _other_file, event):
        if (file.get_basename() != self.theme_file.name or event not in {
            Gio.FileMonitorEvent.CHANGES_DONE_HINT,
            Gio.FileMonitorEvent.CREATED,
            Gio.FileMonitorEvent.MOVED_IN,
        }):
            return
        colors = gtk_theme_colors(self.theme_file)
        if colors:
            self.apply_theme(*colors)

    def on_key_pressed(self, _controller, keyval, _keycode, _state):
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            # Keep the web-app name field's Enter-to-URL focus handoff.
            if self.name and self.name.has_focus():
                return False
            self.confirm()
            return True
        return False

    def notify(self, message):
        subprocess.Popen(["notify-send", "-a", "Noctalia package manager", message])

    def browse_icon(self, *_args):
        chooser = Gtk.FileChooserNative.new(
            "Choose web app icon", self.window, Gtk.FileChooserAction.OPEN,
            "Use icon", "Cancel",
        )
        icon_filter = Gtk.FileFilter()
        icon_filter.set_name("Images")
        for mime in ("image/png", "image/jpeg", "image/webp", "image/x-icon"):
            icon_filter.add_mime_type(mime)
        chooser.add_filter(icon_filter)

        def selected(dialog, response):
            if response == Gtk.ResponseType.ACCEPT:
                file = dialog.get_file()
                if file and file.get_path():
                    self.custom_icon.set_text(file.get_path())

        chooser.connect("response", selected)
        chooser.show()

    def confirm(self, *_args):
        if self.running or self.completed or not self.changes_enabled:
            return
        name = self.name.get_text() if self.name else self.selection["name"]
        extra = (
            self.url.get_text() if self.url else self.selection["subtitle"]
        ) if self.selection["category"] == "web" else ""
        if self.name and (not name.strip() or not extra.startswith("https://")):
            self.status.set_label("Enter a name and HTTPS URL.")
            return
        self.status_path = self.data_dir / f"operation-{time.time_ns()}.json"
        args = [
            sys.executable, BACKEND, "apply", self.selection["mode"],
            self.selection["category"], name, extra, str(self.status_path),
        ]
        if self.custom_icon:
            args.append(self.custom_icon.get_text().strip())
        self.running = True
        self.status.set_label(
            "Preparing AUR build… Authenticate in the password popup when prompted."
            if self.selection["category"] == "aur" and self.selection["mode"] == "install"
            else "Creating web app…" if self.selection["category"] == "web"
            else "Waiting for authorization… Use the password popup when prompted."
        )
        self.progress.set_fraction(0)
        self.progress_determinate = (
            self.selection["mode"] == "install"
            and self.selection["category"] in {"repo", "tui"}
        )
        self.package_steps_known = False
        if self.selection["mode"] == "install" and self.selection["category"] in {"repo", "aur", "tui"}:
            self.download_determinate = False
            self.download_known = False
            self.download_has_transfer = False
            self.download_label.set_label(
                "AUR source download size unavailable" if self.selection["category"] == "aur"
                else "Checking download size…"
            )
            self.download_percent.set_label("—")
            self.download_row.set_visible(True)
            self.download_bar.set_visible(True)
            if self.selection["category"] in {"repo", "tui"}:
                self.count_label.set_label("Install starts after downloads")
                self.percent_label.set_label("—")
            else:
                unit = "app" if len(self.names) == 1 else "apps"
                self.count_label.set_label(f"Installed 0 of {len(self.names)} {unit}")
                self.percent_label.set_label("0%")
            self.progress_row.set_visible(True)
        self.progress.set_visible(True)
        self.confirm_button.set_sensitive(False)
        self.confirm_button.set_visible(False)
        if self.selection["category"] in {"repo", "packages", "tui"}:
            # Killing pkexec may leave its root-owned pacman child running.
            self.cancel_button.set_label("Wait")
            self.cancel_button.set_sensitive(False)
        self.title.set_label("Preparing installation…" if self.action == "Install" else "Preparing removal…")
        try:
            self.start_backend(args)
        except OSError as exc:
            self.running = False
            self.progress.set_visible(False)
            self.download_bar.set_visible(False)
            self.download_row.set_visible(False)
            self.progress_row.set_visible(False)
            self.confirm_button.set_sensitive(True)
            self.confirm_button.set_visible(True)
            self.cancel_button.set_label("Cancel")
            self.cancel_button.set_sensitive(True)
            self.status.set_label(f"Could not start installation: {exc}")
            return
        GLib.timeout_add(400, self.poll)

    def start_backend(self, args):
        if self.running and not self.cancelling:
            subprocess.Popen(args, start_new_session=True)
        return False

    def poll(self):
        if not self.running:
            return False
        if self.download_bar.get_visible() and not self.download_determinate:
            self.download_bar.pulse()
        if not self.progress_determinate:
            self.progress.pulse()
        if not self.status_path or not self.status_path.exists():
            return True
        try:
            result = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True
        if result.get("status") == "running":
            self.update_download(result)
            packages_done = result.get("packages_done")
            packages_total = result.get("packages_total")
            if (
                self.selection["category"] in {"repo", "tui"}
                and isinstance(packages_done, int) and not isinstance(packages_done, bool)
                and isinstance(packages_total, int) and not isinstance(packages_total, bool)
                and 0 < packages_total and 0 <= packages_done < packages_total
            ):
                self.package_steps_known = True
                self.progress_total = packages_total
                self.count_label.set_label(
                    f"Installed {packages_done} of {packages_total} packages"
                )
                self.percent_label.set_label(f"{packages_done * 100 // packages_total}%")
                self.progress_determinate = True
                self.progress.set_fraction(packages_done / packages_total)
            done = result.get("progress_done")
            total = result.get("progress_total")
            if (not self.package_steps_known
                    and self.selection["category"] not in {"repo", "tui"}
                    and isinstance(done, int) and not isinstance(done, bool)
                    and isinstance(total, int) and not isinstance(total, bool)
                    and 0 < total <= len(self.names) and 0 <= done < total):
                self.progress_total = total
                unit = "app" if total == 1 else "apps"
                self.count_label.set_label(f"Installed {done} of {total} {unit}")
                self.percent_label.set_label(f"{done * 100 // total}%")
                if done:
                    self.progress_determinate = True
                    self.progress.set_fraction(done / total)
            message = result.get("message")
            if message:
                self.status.set_label(message)
                self.title.set_label(
                    "Authentication required" if "authorization" in message.lower()
                    else "Installing packages…" if self.action == "Install"
                    else "Removing packages…"
                )
            return True
        state = result.get("status")
        if state == "done":
            if self.download_has_transfer and self.download_bar.get_visible():
                self.download_bar.set_fraction(1)
                self.download_percent.set_label("100%")
                self.download_label.set_label("Download complete")
            else:
                self.download_bar.set_visible(False)
                self.download_row.set_visible(False)
            count = len(self.names)
            label = (f"{count} packages" if count > 1
                     else self.names[0] or "web app")
            self.title.set_label(f"{self.action} complete")
            self.status.set_label(f"{label} {'installed' if self.action == 'Install' else 'removed'} successfully.")
            self.progress.set_fraction(1)
            if self.progress_row.get_visible():
                if self.package_steps_known:
                    self.count_label.set_label(
                        f"Installed {self.progress_total} of {self.progress_total} packages"
                    )
                else:
                    unit = "app" if self.progress_total == 1 else "apps"
                    self.count_label.set_label(
                        f"Installed {self.progress_total} of {self.progress_total} {unit}"
                    )
                self.percent_label.set_label("100%")
            self.progress.set_visible(True)
            self.cancel_button.set_label("Close")
            self.cancel_button.set_sensitive(True)
            self.running = False
            self.completed = True
            self.notify(f"{self.action} complete: {label}")
            GLib.timeout_add(3000, self.close_after_success)
        elif state == "cancelled":
            self.notify("Cancellation requested. Check package state before retrying.")
            self.running = False
            self.window.close()
        else:
            message = str(result.get("message", "Unknown error"))[-350:]
            self.status.set_label("Operation failed: " + message)
            self.progress.set_visible(False)
            self.download_bar.set_visible(False)
            self.download_row.set_visible(False)
            self.progress_row.set_visible(False)
            self.cancel_button.set_label("Close")
            self.cancel_button.set_sensitive(True)
            self.running = False
        return False

    def update_download(self, result):
        total, done = result.get("download_total"), result.get("download_bytes")
        files, completed = result.get("download_files_total"), result.get("download_files_done")
        if not all(isinstance(value, int) and not isinstance(value, bool)
                   for value in (total, done, files, completed)):
            return
        if not (0 <= done <= total and 0 <= completed <= files):
            return
        self.download_known = True
        if total == 0:
            self.download_determinate = True
            self.download_has_transfer = False
            self.download_bar.set_visible(False)
            self.download_label.set_label("No download needed (already cached)")
            self.download_percent.set_label("")
            return
        if result.get("download_source") != "pacman":
            self.download_determinate = False
            self.download_label.set_label(
                f"Waiting for live transfer data · {completed}/{files} files"
            )
            self.download_percent.set_label("—")
            return
        fraction = done / total
        self.download_has_transfer = True
        if completed < files:
            fraction = min(fraction, 0.99)
        self.download_determinate = True
        self.download_bar.set_fraction(fraction)
        self.download_label.set_label(
            f"Pacman download ~{format_size(done)} / {format_size(total)}"
            f" · {completed}/{files} transfers"
        )
        self.download_percent.set_label(f"{round(fraction * 100)}%")

    def close_after_success(self):
        self.window.close()
        return False

    def cancel(self, *_args):
        if not self.running:
            self.window.close()
            return
        if self.selection["category"] in {"repo", "packages", "tui"}:
            self.status.set_label("Pacman is running; wait for it to finish before closing.")
            return
        if self.cancelling:
            return
        self.cancelling = True
        self.cancel_button.set_sensitive(False)
        self.status.set_label("Cancellation requested…")
        subprocess.Popen([sys.executable, BACKEND, "cancel", str(self.status_path)])

    def on_close(self, *_args):
        if self.running:
            self.cancel()
            return True
        return False


def main():
    if len(sys.argv) != 8:
        raise SystemExit("Usage: installer_window.py selection-json data-dir allow-changes accent surface foreground on-primary")
    selection = json.loads(sys.argv[1])
    if selection.get("mode") not in {"install", "remove"} or selection.get("category") not in {
        "repo", "packages", "aur", "tui", "web"
    }:
        raise SystemExit("Invalid selection")
    application = Gtk.Application(
        application_id="dev.apex.NoctaliaInstaller", flags=Gio.ApplicationFlags.NON_UNIQUE
    )
    holder = []
    application.connect(
        "activate",
        lambda app: holder.append(Installer(
            app, selection, sys.argv[2], sys.argv[3] == "true",
            sys.argv[4], sys.argv[5], sys.argv[6], sys.argv[7],
        ))
    )
    application.run([])


if __name__ == "__main__":
    main()
