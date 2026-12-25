#!/usr/bin/env python3
"""Movable GTK confirmation and progress window for launcher operations."""

import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

BACKEND = str(Path(__file__).with_name("backend.py"))


class Installer:
    def __init__(self, application, selection, data_dir, changes_enabled, accent, surface, foreground):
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

        css = Gtk.CssProvider()
        r, g, b = (int(surface[i:i + 2], 16) for i in (1, 3, 5))
        css.load_from_data(
            f"window.apex-installer, window.apex-installer.background {{"
            f" background-color: rgb({r},{g},{b});"
            f" color: {foreground}; border: 2px solid {accent}; }}"
            f"window.apex-installer headerbar {{"
            f" background-color: rgb({r},{g},{b}); color: {foreground}; }}"
            f"window.apex-installer > box {{ background-color: rgb({r},{g},{b}); }}"
            ".apex-installer .heading { font-size: 22px; font-weight: 700; }"
            f".apex-installer .package-details {{"
            f" background-color: rgba({r},{g},{b},0.7);"
            f" border: 1px solid {accent}; border-radius: 12px;"
            f" padding: 12px; color: {foreground}; }}"
            f".apex-installer progressbar progress {{ background-color: {accent};"
            f" border-radius: 6px; min-height: 6px; }}"
            ".apex-installer progressbar trough { min-height: 6px; border-radius: 6px; }"
        )
        Gtk.StyleContext.add_provider_for_display(
            self.window.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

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

        self.details = Gtk.Label(label="Checking package details…", xalign=0, wrap=True)
        self.details.set_selectable(True)
        self.details.add_css_class("package-details")
        details_scroll = Gtk.ScrolledWindow()
        details_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        details_scroll.set_min_content_height(72)
        details_scroll.set_max_content_height(150)
        details_scroll.set_child(self.details)
        if selection["category"] in {"repo", "aur"} and selection["mode"] == "install":
            box.append(details_scroll)
            threading.Thread(target=self.load_details, daemon=True).start()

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
        shortcuts = Gtk.ShortcutController()
        shortcuts.add_shortcut(
            Gtk.Shortcut.new(
                Gtk.KeyvalTrigger.new(0xFF0D, 0),  # Return
                Gtk.CallbackAction.new(lambda *_: self.confirm() or True),
            )
        )
        self.window.add_controller(shortcuts)
        self.window.present()

    def load_details(self):
        try:
            result = subprocess.run(
                [sys.executable, BACKEND, "details", self.selection["category"],
                 " ".join(self.names)],
                capture_output=True, text=True, timeout=25, check=True,
            )
            details = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            details = [{"name": name} for name in self.names]
        GLib.idle_add(self.render_details, details)

    def render_details(self, details):
        lines = []
        for item in details:
            summary = item["name"]
            if item.get("version"):
                summary += f"  ·  {item['version']}"
            if item.get("download"):
                summary += f"  ·  Download {item['download']}"
            lines.append(summary)
            if item.get("description"):
                lines.append(f"  {item['description']}")
        if self.selection["category"] == "repo":
            lines.append("Download size is per package; dependencies may add more.")
        else:
            lines.append("AUR download/build size is not available before installation.")
        self.details.set_label("\n".join(lines))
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
        self.progress.set_visible(True)
        self.confirm_button.set_sensitive(False)
        self.confirm_button.set_visible(False)
        self.title.set_label("Preparing installation…" if self.action == "Install" else "Preparing removal…")
        try:
            self.start_backend(args)
        except OSError as exc:
            self.running = False
            self.progress.set_visible(False)
            self.confirm_button.set_sensitive(True)
            self.confirm_button.set_visible(True)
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
        self.progress.pulse()
        if not self.status_path or not self.status_path.exists():
            return True
        try:
            result = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True
        if result.get("status") == "running":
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
            count = len(self.names)
            label = (f"{count} packages" if count > 1
                     else self.names[0] or "web app")
            self.title.set_label(f"{self.action} complete")
            self.status.set_label(f"{label} {'installed' if self.action == 'Install' else 'removed'} successfully.")
            self.progress.set_fraction(1)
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
            self.cancel_button.set_label("Close")
            self.cancel_button.set_sensitive(True)
            self.running = False
        return False

    def close_after_success(self):
        self.window.close()
        return False

    def cancel(self, *_args):
        if not self.running:
            self.window.close()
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
    if len(sys.argv) != 7:
        raise SystemExit("Usage: installer_window.py selection-json data-dir allow-changes accent surface foreground")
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
            sys.argv[4], sys.argv[5], sys.argv[6],
        ))
    )
    application.run([])


if __name__ == "__main__":
    main()
