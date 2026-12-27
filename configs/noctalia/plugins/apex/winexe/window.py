#!/usr/bin/env python3
"""Explicit test-and-confirm workflow for Windows app launcher creation (Wine + standalone Proton)."""

import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

import backend
import portal_chooser


class Window:
    def __init__(self, app, accent, removal=None):
        self.app = app
        self.exe = None
        self.wine = backend.detect_wine()
        self.proton = backend.detect_proton()
        self.runner_mode = "auto"  # "auto" | "wine" | "proton"
        self.recommended_kind = "wine"
        self.recommended_reason = ""
        self.existing_entry = None
        self.prefix = None
        self.busy = False
        self.tested = False
        self.confirmed = False
        self.window = Gtk.ApplicationWindow(application=app, title="Add Windows app")
        app.hold()
        self.window.connect("destroy", lambda *_: app.release())
        self.window.set_default_size(560, 440)
        self.window.set_resizable(True)
        self.window.add_css_class("nexora-winexe")
        css = Gtk.CssProvider()
        if len(accent) == 7 and accent.startswith("#"):
            try:
                int(accent[1:], 16)
                css.load_from_data(
                    f"window.nexora-winexe {{ background-color: #0B0E13; color: #FFFFFF;"
                    f" border: 2px solid {accent}; }}"
                    "window.nexora-winexe headerbar { background-color: #0B0E13; color: #FFFFFF; }"
                )
                Gtk.StyleContext.add_provider_for_display(
                    self.window.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
                )
            except ValueError:
                pass
        header = Gtk.HeaderBar()
        header.set_title_widget(Gtk.Label(label="Windows app · Wine & Proton"))
        self.window.set_titlebar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for edge in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{edge}")(20)
        self.window.set_child(box)

        if removal:
            identifier, name = removal
            self.status = Gtk.Label(
                label=f"Remove the launcher for {name}?\n"
                      "The original .exe and prefix (including saved data) will be kept.",
                xalign=0, wrap=True,
            )
            box.append(self.status)
            self.remove_button = Gtk.Button(label="Remove launcher")
            self.remove_button.add_css_class("destructive-action")
            self.remove_button.connect("clicked", self.remove_launcher, identifier)
            box.append(self.remove_button)
            self.window.present()
            return

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.path_label = Gtk.Label(label="No executable selected", xalign=0, ellipsize=3)
        self.path_label.set_hexpand(True)
        row.append(self.path_label)
        self.choose = Gtk.Button(label="Choose .exe…")
        self.choose.connect("clicked", self.choose_file)
        row.append(self.choose)
        box.append(row)

        runner_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        runner_row.append(Gtk.Label(label="Runner:", xalign=0))
        self.runner_buttons = {}
        first_btn = None
        for mode, label in (("auto", "Auto"), ("wine", "Wine"), ("proton", "Proton")):
            btn = Gtk.ToggleButton(label=label)
            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self.on_runner_toggled, mode)
            runner_row.append(btn)
            self.runner_buttons[mode] = btn
        self.runner_hint = Gtk.Label(label="", xalign=0, ellipsize=3)
        self.runner_hint.set_hexpand(True)
        runner_row.append(self.runner_hint)
        box.append(runner_row)

        self.status = Gtk.Label(label="", xalign=0, wrap=True)
        box.append(self.status)
        self.setup = Gtk.Button(label="Install runner (requires authentication)")
        self.setup.connect("clicked", self.install)
        box.append(self.setup)

        self.test = Gtk.Button(label="Test-run")
        self.test.connect("clicked", self.start_test)
        box.append(self.test)
        self.success = Gtk.CheckButton(label="I tested the app and it worked fully")
        self.success.connect("toggled", self.confirm_success)
        box.append(self.success)
        self.name = Gtk.Entry(placeholder_text="App name")
        self.name.connect("changed", lambda *_: self.update())
        box.append(self.name)
        self.icon = Gtk.Entry(placeholder_text="Optional PNG icon (auto-detect when available)")
        self.icon.connect("changed", lambda *_: self.update())
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.icon.set_hexpand(True)
        row.append(self.icon)
        browse_icon = Gtk.Button(label="Browse…")
        browse_icon.connect("clicked", self.choose_icon)
        row.append(browse_icon)
        box.append(row)
        self.save = Gtk.Button(label="Create app launcher")
        self.save.add_css_class("suggested-action")
        self.save.connect("clicked", self.create)
        box.append(self.save)
        self.update()
        self.window.present()

    def active_runner_kind(self):
        mode = getattr(self, "runner_mode", "wine")
        return getattr(self, "recommended_kind", "wine") if mode == "auto" else mode

    def active_runner_path(self):
        return getattr(self, "proton", None) if self.active_runner_kind() == "proton" else getattr(self, "wine", None)

    def on_runner_toggled(self, button, mode):
        if not button.get_active() or self.runner_mode == mode:
            return
        self.runner_mode = mode
        self.tested = False
        self.confirmed = False
        self.success.set_active(False)
        self.update()

    def update(self):
        kind = self.active_runner_kind()
        runner = self.active_runner_path()
        label_kind = "Proton" if kind == "proton" else "Wine"
        runtime = backend.proton_runtime_status() if kind == "proton" and runner else None
        self.setup.set_label(
            ("Install Standalone Proton (umu-launcher)" if not runner
             else f"Download Proton runtime (~{runtime['estimated_mb']} MB)")
            if kind == "proton" else "Install Wine (requires authentication)"
        )
        self.test.set_label(f"Test-run with {label_kind}")
        self.setup.set_visible(
            (not runner and backend.is_arch()) or bool(runtime and not runtime["ready"])
        )
        self.choose.set_sensitive(not self.busy)
        self.setup.set_sensitive(not self.busy)
        for btn in self.runner_buttons.values():
            btn.set_sensitive(not self.busy)
        self.test.set_sensitive(bool(self.exe and runner and not self.busy))
        self.success.set_sensitive(self.tested and not self.busy)
        editable = self.confirmed and not self.busy
        self.name.set_sensitive(editable)
        self.icon.set_sensitive(editable)
        self.save.set_label("Update app launcher" if getattr(self, "existing_entry", None) else "Create app launcher")
        self.save.set_sensitive(editable and bool(self.name.get_text().strip()))

        if self.runner_mode == "auto" and self.recommended_reason:
            self.runner_hint.set_label(f"→ {label_kind}")
        else:
            self.runner_hint.set_label("")

        if not runner and not self.busy:
            if kind == "proton":
                self.status.set_label(
                    "Standalone Proton (umu-launcher) not found. Approve installation below to continue."
                    if backend.is_arch() else "umu-run not found. Install umu-launcher, then reopen."
                )
            else:
                self.status.set_label(
                    "Wine not found. Approve installation below to continue."
                    if backend.is_arch() else "Wine not found. Install Wine for this system, then reopen."
                )
        elif runner and not self.exe and not self.busy:
            self.status.set_label(
                "umu-launcher is installed. Download the Proton runtime above, or choose an .exe."
                if runtime and not runtime["ready"] else f"Using {label_kind}: {runner}"
            )
        elif self.exe and self.recommended_reason and not self.tested and not self.busy:
            prefix_note = "Auto: " if self.runner_mode == "auto" else f"Manual ({label_kind}): "
            existing = getattr(self, "existing_entry", None)
            rt_note = ""
            if kind == "proton" and runner:
                rt = backend.proton_runtime_status()
                if not rt["ready"]:
                    rt_note = (
                        f" Proton runtime is not installed yet (~{rt['estimated_mb']} MB one-time download; "
                        "Test-run will open the download screen)."
                    )
            if existing:
                old_kind = "Proton" if existing.get("runner_kind") == "proton" else "Wine"
                self.status.set_label(
                    f"Existing launcher ({old_kind}) — saves stay shared when switching runners. "
                    f"{prefix_note}{self.recommended_reason}.{rt_note}"
                )
            else:
                self.status.set_label(f"{prefix_note}{self.recommended_reason}.{rt_note}")

    def work(self, action, done):
        self.busy = True
        self.update()

        def run():
            try:
                result, error = action(), None
            except Exception as exc:
                result, error = None, str(exc)
            GLib.idle_add(done, result, error)

        threading.Thread(target=run, daemon=True).start()

    def choose_file(self, *_):
        def selected(path, error):
            if error:
                self.status.set_label(error)
            if not path:
                return
            try:
                exe = backend.check_exe(path)
            except (OSError, ValueError, TypeError) as exc:
                self.status.set_label(str(exc))
                return
            self.exe = exe
            self.recommended_kind, self.recommended_reason = backend.recommend_runner(exe)
            self.existing_entry = backend.find_existing_for_exe(exe)
            self.prefix = backend.prefix_for_exe(exe)
            self.tested = False
            self.confirmed = False
            self.success.set_active(False)
            self.name.set_text(
                self.existing_entry["name"] if self.existing_entry else backend.suggested_name(exe)
            )
            self.path_label.set_label(str(exe))
            self.update()

        portal_chooser.choose_file("Choose Windows executable", ["*.exe", "*.EXE"], selected)

    def choose_icon(self, *_):
        def selected(path, error):
            if error:
                self.status.set_label(error)
            elif path:
                self.icon.set_text(path)

        portal_chooser.choose_file("Choose PNG icon", ["*.png", "*.PNG"], selected)

    def install(self, *_):
        kind = self.active_runner_kind()
        if kind == "proton" and self.proton:
            runtime = backend.proton_runtime_status()
            if not runtime["ready"]:
                self.open_proton_setup_popup(runtime, self.proton, continue_to_test=False)
            return
        pkg = "umu-launcher" if kind == "proton" else "wine"
        title = "Install Standalone Proton (umu-launcher)?" if kind == "proton" else "Install system Wine?"
        dialog = Gtk.AlertDialog(
            message=title,
            detail=f"This runs pkexec pacman -S --needed --noconfirm {pkg}. Your password may be requested. No package is installed without your approval.",
            buttons=["Cancel", "Install"],
            cancel_button=0, default_button=0,
        )
        dialog.choose(self.window, None, lambda d, r: self.install_choice(d, r, kind))

    def install_choice(self, dialog, result, kind):
        try:
            accepted = dialog.choose_finish(result) == 1
        except GLib.Error:
            return
        if not accepted:
            return
        self.status.set_label("Installing Standalone Proton…" if kind == "proton" else "Installing Wine…")

        def done(runner, error):
            self.busy = False
            if kind == "proton":
                self.proton = runner
            else:
                self.wine = runner
            self.update()
            self.status.set_label(error or f"{'Proton' if kind == 'proton' else 'Wine'} ready: {runner}")

        self.work(backend.install_proton if kind == "proton" else backend.install_wine, done)

    def start_test(self, *_):
        self.tested = False
        self.confirmed = False
        self.success.set_active(False)
        kind = self.active_runner_kind()
        runner = self.active_runner_path()
        if kind == "proton":
            rt = backend.proton_runtime_status()
            if not rt["ready"]:
                self.open_proton_setup_popup(rt, runner)
                return
        self._launch_test_run(kind, runner)

    def proton_setup_prefix(self, continue_to_test):
        return self.prefix if continue_to_test else backend.app_home() / "runtime-setup"

    def open_proton_setup_popup(self, rt_status, runner, continue_to_test=True):
        popup = Gtk.Window(
            transient_for=self.window,
            modal=True,
            title="First-Time Proton Setup",
        )
        popup.set_default_size(500, 300)
        popup.set_resizable(True)
        popup.add_css_class("nexora-winexe")

        header = Gtk.HeaderBar()
        header.set_title_widget(Gtk.Label(label="First-Time Proton Setup"))
        popup.set_titlebar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for edge in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{edge}")(20)
        popup.set_child(box)

        missing_lines = "\n".join(f"• {item}" for item in rt_status["missing"])
        headline = Gtk.Label(
            label="Standalone Proton runtime is not installed yet.",
            xalign=0, wrap=True,
        )
        box.append(headline)

        info = Gtk.Label(
            label=(
                f"First-time setup needs to download:\n{missing_lines}\n\n"
                f"One-time download (~{rt_status['estimated_mb']} MB total). "
                "Usually takes 1–3 minutes depending on your internet speed."
            ),
            xalign=0, wrap=True,
        )
        box.append(info)

        stage_label = Gtk.Label(label="", xalign=0, wrap=True)
        stage_label.set_visible(False)
        box.append(stage_label)

        progress = Gtk.ProgressBar()
        progress.set_show_text(True)
        progress.set_visible(False)
        box.append(progress)

        eta_label = Gtk.Label(label="", xalign=0, wrap=True)
        eta_label.set_visible(False)
        box.append(eta_label)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        cancel_btn = Gtk.Button(label="Cancel")
        download_btn = Gtk.Button(label="Download & Continue" if continue_to_test else "Download runtime")
        download_btn.add_css_class("suggested-action")
        btn_row.append(cancel_btn)
        btn_row.append(download_btn)
        box.append(btn_row)

        cancel_event = threading.Event()
        downloading = {"active": False, "closed": False}

        def on_cancel(*_):
            if downloading["active"]:
                cancel_event.set()
                cancel_btn.set_sensitive(False)
                eta_label.set_label("Cancelling download…")
            else:
                downloading["closed"] = True
                popup.close()

        def on_close_request(*_):
            downloading["closed"] = True
            if downloading["active"]:
                cancel_event.set()
            return False

        def on_progress(stage, detail, fraction):
            def apply_ui():
                if downloading["closed"]:
                    return False
                stage_label.set_label(stage)
                eta_label.set_label(detail)
                if fraction is None:
                    progress.pulse()
                    progress.set_text("Working…")
                else:
                    progress.set_fraction(max(0.0, min(1.0, fraction)))
                    progress.set_text(f"{int(round(fraction * 100))}%")
                return False

            GLib.idle_add(apply_ui)

        def on_download(*_):
            downloading["active"] = True
            self.busy = True
            self.update()
            download_btn.set_visible(False)
            stage_label.set_visible(True)
            progress.set_visible(True)
            eta_label.set_visible(True)
            stage_label.set_label("Starting first-time Proton download…")
            eta_label.set_label("Preparing download…")

            def worker():
                try:
                    backend.setup_proton_runtime(
                        runner, self.proton_setup_prefix(continue_to_test),
                        on_progress=on_progress, cancel_event=cancel_event,
                    )
                    err = None
                except Exception as exc:
                    err = str(exc)
                GLib.idle_add(finish, err)

            def finish(err):
                downloading["active"] = False
                downloading["closed"] = True
                self.finish_proton_setup(popup, runner, continue_to_test, err)
                return False

            threading.Thread(target=worker, daemon=True).start()

        cancel_btn.connect("clicked", on_cancel)
        download_btn.connect("clicked", on_download)
        popup.connect("close-request", on_close_request)
        popup.present()

    def finish_proton_setup(self, popup, runner, continue_to_test, error):
        self.busy = False
        self.update()
        popup.close()
        if error:
            self.status.set_label(f"Proton setup interrupted: {error}")
        elif continue_to_test:
            self._launch_test_run("proton", runner)
        else:
            self.status.set_label("Proton is ready. Choose an .exe whenever you want to add an app.")

    def _launch_test_run(self, kind, runner):
        prefix, exe = self.prefix, self.exe
        self.status.set_label(
            "Starting app with standalone Proton…"
            if kind == "proton" else
            "Preparing a separate Wine prefix; first run may take a while…"
        )

        def action():
            backend.prepare_prefix(runner, prefix, runner_kind=kind)
            return backend.start_exe(runner, prefix, exe, runner_kind=kind)

        def done(process, error):
            self.busy = False
            if not error:
                self.tested = True
                self.status.set_label(
                    "Test started. Try the app. Check the box only if it works fully; "
                    "closing the app after testing is OK."
                )
                GLib.timeout_add(1500, self.check_process, process)
            else:
                self.status.set_label(f"Test failed: {error}")
            self.update()

        self.work(action, done)

    def check_process(self, process):
        result = process.poll()
        if result is not None and not self.confirmed:
            self.status.set_label(
                f"Test process exited (code {result}). Confirm only if the app worked fully."
            )
        return False

    def confirm_success(self, button):
        self.confirmed = self.tested and button.get_active()
        if self.confirmed:
            self.status.set_label(
                "Name and icon are editable. Keep the .exe and its nearby files in place."
            )
        self.update()

    def create(self, *_):
        kind = self.active_runner_kind()
        runner = self.active_runner_path()
        if not (self.tested and self.confirmed and self.exe and runner):
            return
        self.status.set_label("Creating desktop entry…")
        exe, prefix = self.exe, self.prefix
        name, icon = self.name.get_text(), self.icon.get_text().strip()

        def done(entry, error):
            self.busy = False
            self.update()
            if error:
                self.status.set_label(f"Could not create launcher: {error}")
            else:
                self.window.close()

        existing = getattr(self, "existing_entry", None)
        existing_id = existing["id"] if existing and not existing.get("legacy") else None
        legacy_id = f"legacy:{existing['id']}" if existing and existing.get("legacy") else None

        def save_action():
            entry = backend.save(
                exe, runner, prefix, name, icon, runner_kind=kind, existing_id=existing_id
            )
            if legacy_id:
                try:
                    backend.remove(legacy_id)
                except ValueError:
                    pass
            return entry

        self.work(save_action, done)

    def remove_launcher(self, _button, identifier):
        self.remove_button.set_sensitive(False)
        self.status.set_label("Removing launcher…")

        def work():
            try:
                backend.remove(identifier)
                error = None
            except Exception as exc:
                error = str(exc)
            GLib.idle_add(done, error)

        def done(error):
            if error:
                self.remove_button.set_sensitive(True)
                self.status.set_label(f"Could not remove launcher: {error}")
            else:
                self.window.close()

        threading.Thread(target=work, daemon=True).start()


def main():
    accent = sys.argv[1] if len(sys.argv) > 1 else ""
    removal = (
        (sys.argv[3], sys.argv[4])
        if len(sys.argv) == 5 and sys.argv[2] in ("remove", "--remove")
        else None
    )
    app = Gtk.Application(application_id="dev.apex.NoctaliaWinexe", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", lambda application: Window(application, accent, removal))
    app.run([])


if __name__ == "__main__":
    main()
