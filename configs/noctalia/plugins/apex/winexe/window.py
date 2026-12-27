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
    direct = False
    direct_offer = False
    already_running = False

    def __init__(self, app, accent, removal=None, initial_exe=None, already_running=False):
        self.app = app
        self.exe = None
        self.direct = initial_exe is not None
        self.direct_offer = False
        self.already_running = already_running
        self.installer_before = {}
        self.shortcut_target = None
        self.candidates = []
        self.wine = backend.detect_wine()
        self.proton = backend.detect_proton()
        self.both_runners = bool(self.direct and self.wine and self.proton)
        self.runner_mode = "proton" if self.direct else "auto"  # "auto" | "wine" | "proton"
        self.recommended_kind = "wine"
        self.recommended_reason = ""
        self.existing_entry = None
        self.prefix = None
        self.busy = False
        self.tested = False
        self.confirmed = False
        self.window = Gtk.ApplicationWindow(
            application=app, title="Open Windows app" if self.direct else "Add Windows app"
        )
        app.hold()
        self.window.connect("destroy", lambda *_: app.release())
        self.window.set_default_size(560, 520 if self.direct else 440)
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
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(box)
        self.window.set_child(scroll)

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
        self.choose.set_visible(not self.direct)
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
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self.on_runner_toggled, mode)
            runner_row.append(btn)
            self.runner_buttons[mode] = btn
        self.runner_buttons[self.runner_mode].set_active(True)
        self.runner_hint = Gtk.Label(label="", xalign=0, ellipsize=3)
        self.runner_hint.set_hexpand(True)
        runner_row.append(self.runner_hint)
        box.append(runner_row)
        self.remember_runner = Gtk.CheckButton(label="Always use this runner for this app")
        self.remember_runner.set_visible(self.both_runners)
        box.append(self.remember_runner)

        self.status = Gtk.Label(label="", xalign=0, wrap=True)
        box.append(self.status)
        self.setup = Gtk.Button(label="Install runner (requires authentication)")
        self.setup.connect("clicked", self.install)
        box.append(self.setup)

        self.test = Gtk.Button(label="Test-run")
        self.test.connect("clicked", self.start_test)
        self.test.set_visible(not already_running)
        box.append(self.test)
        self.success = Gtk.CheckButton(label="I tested the app and it worked fully")
        self.success.connect("toggled", self.confirm_success)
        self.success.set_visible(not self.direct)
        box.append(self.success)
        self.installer = Gtk.CheckButton(label="This .exe installs another app")
        self.installer.set_visible(self.direct)
        self.installer.connect("toggled", self.installer_changed)
        box.append(self.installer)
        self.target_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.target_box.append(Gtk.Label(label="Shortcut target", xalign=0))
        target_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.target_list = Gtk.DropDown.new_from_strings(["Use the opened .exe"])
        self.target_list.set_hexpand(True)
        self.target_list.connect("notify::selected", self.select_shortcut_target)
        target_row.append(self.target_list)
        self.refresh_target = Gtk.Button(label="Find installed app")
        self.refresh_target.connect("clicked", self.refresh_installed_apps)
        target_row.append(self.refresh_target)
        self.browse_target = Gtk.Button(label="Browse…")
        self.browse_target.connect("clicked", self.browse_shortcut_target)
        target_row.append(self.browse_target)
        self.target_box.append(target_row)
        self.target_box.set_visible(False)
        box.append(self.target_box)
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
        self.browse_icon_button = browse_icon
        self.search_icon_button = Gtk.Button(label="Search icons…")
        self.search_icon_button.connect("clicked", self.search_icon)
        self.search_icon_button.set_visible(self.direct)
        row.append(self.search_icon_button)
        box.append(row)
        self.generic_icon = Gtk.CheckButton(label="Use generic icon instead")
        self.generic_icon.set_visible(self.direct)
        self.generic_icon.connect("toggled", lambda *_: self.update())
        box.append(self.generic_icon)
        self.save = Gtk.Button(label="Create app launcher")
        self.save.add_css_class("suggested-action")
        self.save.connect("clicked", self.create)
        box.append(self.save)
        self.never_offer = Gtk.CheckButton(label="Never ask about a shortcut for this app again")
        self.never_offer.connect("toggled", self.shortcut_prompt_changed)
        self.never_offer.set_visible(False)
        box.append(self.never_offer)
        self.skip = Gtk.Button(label="No shortcut · just run")
        self.skip.connect("clicked", self.skip_shortcut)
        self.skip.set_visible(False)
        box.append(self.skip)
        self.update()
        if initial_exe is not None:
            self.set_executable(initial_exe)
            if already_running:
                self.tested = True
                self.direct_offer = True
                self.update()
                self.status.set_label("App opened. Create a launcher, or skip to be asked next time.")
                if self.installer.get_active():
                    self.refresh_installed_apps()
        self.window.present()

    def active_runner_kind(self):
        mode = getattr(self, "runner_mode", "wine")
        return getattr(self, "recommended_kind", "wine") if mode == "auto" else mode

    def active_runner_path(self):
        return getattr(self, "proton", None) if self.active_runner_kind() == "proton" else getattr(self, "wine", None)

    def default_runner_selected(self):
        if self.both_runners:
            return self.remember_runner.get_active()
        previous = backend.direct_choice(self.exe)
        return bool(previous and previous["default_runner"])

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
        self.test.set_label(f"Run with {label_kind}" if self.direct else f"Test-run with {label_kind}")
        self.setup.set_visible(
            (not runner and backend.is_arch()) or bool(runtime and not runtime["ready"])
        )
        self.choose.set_sensitive(not self.busy)
        self.setup.set_sensitive(not self.busy)
        for btn in self.runner_buttons.values():
            btn.set_sensitive(not self.busy and not self.already_running)
        if self.direct:
            self.remember_runner.set_sensitive(not self.busy and not self.already_running)
        self.test.set_sensitive(bool(
            self.exe and runner and not self.busy and (not self.direct or not runtime or runtime["ready"])
        ))
        self.success.set_sensitive(self.tested and not self.busy)
        editable = (self.confirmed or self.direct_offer) and not self.busy
        self.name.set_sensitive(editable)
        self.icon.set_sensitive(editable and not self.generic_icon.get_active())
        self.browse_icon_button.set_sensitive(editable and not self.generic_icon.get_active())
        self.search_icon_button.set_sensitive(editable and not self.generic_icon.get_active())
        self.generic_icon.set_sensitive(editable)
        self.skip.set_visible(self.direct and self.direct_offer)
        if self.direct:
            self.never_offer.set_visible(self.direct_offer)
        self.target_box.set_visible(self.direct and self.direct_offer)
        self.save.set_label("Update app launcher" if getattr(self, "existing_entry", None) else "Create app launcher")
        self.save.set_sensitive(editable and bool(self.name.get_text().strip())
                                and (not self.direct or self.shortcut_target is not None))
        if self.direct:
            self.refresh_target.set_sensitive(not self.busy)
            self.browse_target.set_sensitive(not self.busy)
            self.installer.set_sensitive(not self.busy and not self.direct_offer)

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
                        "Approve the download above to continue)."
                    )
            if existing:
                old_kind = "Proton" if existing.get("runner_kind") == "proton" else "Wine"
                self.status.set_label(
                    f"Existing launcher ({old_kind}) — saves stay shared when switching runners. "
                    f"{prefix_note}{self.recommended_reason}.{rt_note}"
                )
            else:
                self.status.set_label(f"{prefix_note}{self.recommended_reason}.{rt_note}")
        if self.direct and self.exe and not self.tested and not self.busy and runner and (
                kind != "proton" or not runtime or runtime["ready"]):
            self.status.set_label(
                f"Ready to open with {label_kind}. Choose Wine or Proton for this run; "
                "tick Always use this runner to skip this choice next time."
                if self.both_runners else
                f"Ready to open with {label_kind}. Run it, then choose whether to add a shortcut."
            )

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

    def set_executable(self, path):
        exe = backend.check_exe(path)
        self.exe = exe
        self.shortcut_target = exe if not backend.is_installer(exe) else None
        self.recommended_kind, self.recommended_reason = backend.recommend_runner(exe)
        self.existing_entry = backend.find_existing_for_exe(exe)
        self.prefix = backend.prefix_for_exe(exe)
        if self.direct:
            remembered = backend.direct_choice(exe)
            selected = (remembered or self.existing_entry or {}).get("runner_kind")
            if selected in self.runner_buttons:
                self.runner_buttons[selected].set_active(True)
            self.remember_runner.set_active(bool(remembered and remembered["default_runner"]))
            self.installer.set_active(backend.is_installer(exe))
        self.tested = False
        self.confirmed = False
        self.success.set_active(False)
        self.name.set_text(
            self.existing_entry["name"] if self.existing_entry else backend.suggested_name(exe)
        )
        self.path_label.set_label(str(exe))
        self.update()

    def installer_changed(self, button):
        if not self.exe or not self.direct:
            return
        self.shortcut_target = None if button.get_active() else self.exe
        self.update()

    def choose_file(self, *_):
        def selected(path, error):
            if error:
                self.status.set_label(error)
            if not path:
                return
            try:
                self.set_executable(path)
            except (OSError, ValueError, TypeError) as exc:
                self.status.set_label(str(exc))

        portal_chooser.choose_file("Choose Windows executable", ["*.exe", "*.EXE"], selected)

    def choose_icon(self, *_):
        def selected(path, error):
            if error:
                self.status.set_label(error)
            elif path:
                self.icon.set_text(path)
                if self.direct:
                    self.generic_icon.set_active(False)

        portal_chooser.choose_file("Choose PNG icon", ["*.png", "*.PNG"], selected)

    def search_icon(self, *_):
        popup = Gtk.Window(transient_for=self.window, modal=True, title="Search launcher icons")
        popup.set_default_size(480, 440)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for edge in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{edge}")(20)
        popup.set_child(box)
        box.append(Gtk.Label(label="Search Iconify · Simple Icons and Lucide", xalign=0))
        search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        query = Gtk.Entry(placeholder_text="App or icon name")
        query.set_hexpand(True)
        query.set_text(self.name.get_text())
        search_row.append(query)
        search = Gtk.Button(label="Search")
        search_row.append(search)
        box.append(search_row)
        message = Gtk.Label(label="Search, then select an icon to preview.", xalign=0, wrap=True)
        box.append(message)
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(200)
        scroll.set_vexpand(True)
        results = Gtk.ListBox()
        scroll.set_child(results)
        box.append(scroll)
        preview = Gtk.Image()
        preview.set_pixel_size(64)
        box.append(preview)
        box.append(Gtk.Label(
            label="Simple Icons logos may be trademarks. You can also use your own PNG or the generic icon.",
            xalign=0, wrap=True,
        ))
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_halign(Gtk.Align.END)
        source = Gtk.LinkButton.new_with_label(
            "https://icon-sets.iconify.design/", "Browse Iconify"
        )
        buttons.append(source)
        use = Gtk.Button(label="Use selected icon")
        use.set_sensitive(False)
        buttons.append(use)
        box.append(buttons)
        state = {"closed": False, "icons": [], "chosen": None, "request": 0}
        popup.connect("destroy", lambda *_: state.__setitem__("closed", True))

        def async_job(action, callback):
            def work():
                try:
                    value, error = action(), None
                except Exception as exc:
                    value, error = None, str(exc)
                GLib.idle_add(callback, value, error)

            threading.Thread(target=work, daemon=True).start()

        def on_search(*_):
            state["request"] += 1
            request = state["request"]
            search.set_sensitive(False)
            use.set_sensitive(False)
            state["chosen"] = None
            message.set_label("Searching Iconify…")

            def finished(icons, error):
                if state["closed"] or request != state["request"]:
                    return False
                search.set_sensitive(True)
                state["icons"] = icons or []
                while child := results.get_first_child():
                    results.remove(child)
                if error:
                    message.set_label(f"Icon search failed: {error}")
                else:
                    message.set_label(
                        f"{len(state['icons'])} results. Select one to preview."
                        if icons else "No icons found. Try another search or use a local image."
                    )
                    for icon_id in state["icons"]:
                        row = Gtk.ListBoxRow()
                        row.set_child(Gtk.Label(label=icon_id.replace(":", " · "), xalign=0))
                        results.append(row)
                return False

            async_job(lambda: backend.search_icons(query.get_text()), finished)

        def on_selected(_list, row):
            if row is None or row.get_index() >= len(state["icons"]):
                return
            icon_id = state["icons"][row.get_index()]
            state["request"] += 1
            request = state["request"]
            state["chosen"] = None
            use.set_sensitive(False)
            message.set_label(f"Loading {icon_id}…")

            def finished(path, error):
                if state["closed"] or request != state["request"]:
                    return False
                if error:
                    message.set_label(f"Could not load icon: {error}")
                else:
                    state["chosen"] = path
                    preview.set_from_file(str(path))
                    use.set_sensitive(True)
                    message.set_label(f"Selected {icon_id}")
                return False

            async_job(lambda: backend.fetch_icon(icon_id), finished)

        def use_selected(*_):
            if state["chosen"]:
                self.icon.set_text(str(state["chosen"]))
                self.generic_icon.set_active(False)
                popup.close()

        search.connect("clicked", on_search)
        query.connect("activate", on_search)
        results.connect("row-selected", on_selected)
        use.connect("clicked", use_selected)
        popup.present()
        query.grab_focus()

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
            if self.direct and not error:
                if kind == "proton" and not backend.proton_runtime_status()["ready"]:
                    self.open_proton_setup_popup(backend.proton_runtime_status(), runner)
                else:
                    self._launch_test_run(kind, runner)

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
        direct = self.direct
        self.status.set_label(
            "Starting app with standalone Proton…"
            if kind == "proton" else
            "Preparing a separate Wine prefix; first run may take a while…"
        )

        def action():
            backend.prepare_prefix(runner, prefix, runner_kind=kind)
            before = backend.installed_executables(prefix) if direct else {}
            process = backend.start_exe(runner, prefix, exe, runner_kind=kind)
            return process, before

        def done(result, error):
            self.busy = False
            if not error:
                process, before = result
                self.tested = True
                if self.direct:
                    previous = backend.direct_choice(exe)
                    ask_shortcut = previous["ask_shortcut"] if previous else True
                    default_runner = self.default_runner_selected()
                    try:
                        backend.remember_direct_choice(
                            exe, kind, ask_shortcut=ask_shortcut,
                            default_runner=default_runner,
                        )
                    except (OSError, ValueError) as exc:
                        self.status.set_label(f"App started, but the next-open preference was not saved: {exc}")
                    self.direct_offer = ask_shortcut and not self.existing_entry
                    self.installer_before = before
                    if not self.direct_offer:
                        self.window.close()
                        return
                    if self.installer.get_active():
                        self.status.set_label(
                            "Installer started. When it finishes, choose the installed app for a shortcut."
                        )
                        GLib.timeout_add(1500, self.check_direct_installer, process)
                    else:
                        self.status.set_label("App started. Add it to the launcher, or skip.")
                else:
                    self.status.set_label(
                        "Test started. Try the app. Check the box only if it works fully; "
                        "closing the app after testing is OK."
                    )
                    GLib.timeout_add(1500, self.check_process, process)
            else:
                self.status.set_label(f"Could not start: {error}" if self.direct else f"Test failed: {error}")
            self.update()

        self.work(action, done)

    def check_process(self, process):
        result = process.poll()
        if result is not None and not self.confirmed:
            self.status.set_label(
                f"Test process exited (code {result}). Confirm only if the app worked fully."
            )
        return False

    def check_direct_installer(self, process):
        if process.poll() is None:
            return True
        if self.shortcut_target is None and self.window.get_visible():
            self.refresh_installed_apps()
        return False

    def refresh_installed_apps(self, *_):
        if not self.direct_offer or self.busy or not self.exe:
            return
        self.status.set_label("Looking for new apps in this Windows prefix…")

        def done(candidates, error):
            self.busy = False
            if error:
                self.status.set_label(f"Could not scan installed apps: {error}")
                return
            self.candidates = candidates
            labels = ["Choose installed app…"]
            labels.extend(str(path.relative_to(self.prefix)) for path in candidates)
            self.target_list.set_model(Gtk.StringList.new(labels))
            self.shortcut_target = None
            self.update()
            self.status.set_label(
                f"Found {len(candidates)} possible app(s). Select the correct .exe before saving."
                if candidates else
                "No new app found in this prefix. Wait for setup to finish, refresh, or browse for its .exe."
            )

        self.work(lambda: backend.installed_candidates(self.prefix, self.installer_before), done)

    def select_shortcut_target(self, dropdown, _param):
        if not self.direct_offer or not self.candidates:
            return
        index = dropdown.get_selected()
        if not 1 <= index <= len(self.candidates):
            self.shortcut_target = None
        else:
            self.shortcut_target = self.candidates[index - 1]
            self.name.set_text(backend.suggested_name(self.shortcut_target))
        self.update()

    def browse_shortcut_target(self, *_):
        def selected(path, error):
            if error:
                self.status.set_label(error)
            elif path:
                try:
                    self.shortcut_target = backend.check_exe(path)
                    self.name.set_text(backend.suggested_name(self.shortcut_target))
                    self.status.set_label(f"Shortcut will open: {self.shortcut_target}")
                    self.update()
                except (OSError, ValueError) as exc:
                    self.status.set_label(str(exc))

        portal_chooser.choose_file("Choose the installed app .exe", ["*.exe", "*.EXE"], selected)

    def skip_shortcut(self, *_):
        self.window.close()

    def shortcut_prompt_changed(self, button):
        if not self.direct_offer or not self.exe:
            return
        try:
            backend.remember_direct_choice(
                self.exe, self.active_runner_kind(),
                ask_shortcut=not button.get_active(),
                default_runner=self.default_runner_selected(),
            )
        except (OSError, ValueError) as exc:
            self.status.set_label(f"Could not save the shortcut preference: {exc}")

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
        if not (self.tested and (self.confirmed or self.direct_offer) and self.exe and runner):
            return
        if self.direct and not self.shortcut_target:
            self.status.set_label("Choose the installed app .exe before creating a shortcut.")
            return
        self.status.set_label("Creating desktop entry…")
        exe, prefix = self.shortcut_target if self.direct else self.exe, self.prefix
        name = self.name.get_text()
        generic = self.direct and self.generic_icon.get_active()
        icon = "" if generic else self.icon.get_text().strip()

        def done(entry, error):
            self.busy = False
            self.update()
            if error:
                self.status.set_label(f"Could not create launcher: {error}")
            else:
                if self.direct:
                    try:
                        backend.remember_direct_choice(
                            self.exe, kind, ask_shortcut=False,
                            default_runner=self.default_runner_selected(),
                        )
                    except (OSError, ValueError):
                        pass  # The launcher is saved; the next open can ask again.
                self.window.close()

        existing = getattr(self, "existing_entry", None)
        if self.direct and exe != self.exe:
            existing = backend.find_existing_for_exe(exe)
        existing_id = existing["id"] if existing and not existing.get("legacy") else None
        legacy_id = f"legacy:{existing['id']}" if existing and existing.get("legacy") else None

        def save_action():
            entry = backend.save(
                exe, runner, prefix, name, icon, runner_kind=kind, existing_id=existing_id,
                use_generic_icon=generic,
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
    already_running = len(sys.argv) == 3 and sys.argv[1] == "--offer"
    direct = sys.argv[2] if len(sys.argv) == 3 and sys.argv[1] in ("--open", "--offer") else None
    accent = "" if direct else sys.argv[1] if len(sys.argv) > 1 else ""
    removal = (
        (sys.argv[3], sys.argv[4])
        if len(sys.argv) == 5 and sys.argv[2] in ("remove", "--remove")
        else None
    )
    app = Gtk.Application(application_id="dev.apex.NoctaliaWinexe", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", lambda application: Window(
        application, accent, removal, direct, already_running,
    ))
    app.run([])


if __name__ == "__main__":
    main()
