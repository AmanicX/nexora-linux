"""Headless checks for the package installation popup's operation states."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "configs/noctalia/plugins/apex/package-manager/installer_window.py"
SPEC = importlib.util.spec_from_file_location("noctalia_package_window", FILE)
window_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(window_module)


class InstallerWindowTests(unittest.TestCase):
    def make_installer(self, directory):
        installer = object.__new__(window_module.Installer)
        installer.selection = {"mode": "install", "category": "aur", "name": "example-bin"}
        installer.names = ["example-bin"]
        installer.completed = False
        installer.progress_determinate = False
        installer.download_determinate = False
        installer.download_known = False
        installer.download_has_transfer = False
        installer.package_steps_known = False
        installer.progress_total = 1
        installer.data_dir = Path(directory)
        installer.changes_enabled = True
        installer.running = False
        installer.cancelling = False
        installer.action = "Install"
        installer.name = None
        installer.url = None
        installer.custom_icon = None
        installer.status = Mock()
        installer.title = Mock()
        installer.details = Mock()
        installer.count_label = Mock()
        installer.percent_label = Mock()
        installer.progress_row = Mock()
        installer.progress_row.get_visible.return_value = True
        installer.progress = Mock()
        installer.download_row = Mock()
        installer.download_label = Mock()
        installer.download_percent = Mock()
        installer.download_bar = Mock()
        installer.download_bar.get_visible.return_value = True
        installer.confirm_button = Mock()
        installer.cancel_button = Mock()
        installer.window = Mock()
        installer.notify = Mock()
        return installer

    def test_aur_install_runs_in_backend_and_pulses_until_done(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            with patch.object(window_module.subprocess, "Popen") as popen, \
                 patch.object(window_module.GLib, "timeout_add") as timeout:
                installer.confirm()
                self.assertTrue(installer.running)
                self.assertEqual(popen.call_count, 1)
                argv = popen.call_args.args[0]
                self.assertEqual(argv[1:6], [
                    window_module.BACKEND, "apply", "install", "aur", "example-bin"
                ])
                self.assertNotIn("kitty", argv)
                installer.progress.set_visible.assert_called_with(True)
                timeout.assert_called_once()

                self.assertTrue(installer.poll())
                installer.progress.pulse.assert_called()
                installer.status_path.write_text(json.dumps({"status": "done"}))
                self.assertFalse(installer.poll())
                installer.window.close.assert_not_called()
                installer.notify.assert_called_once()
                timeout.assert_any_call(3000, installer.close_after_success)
                installer.status.set_label.assert_called_with(
                    "example-bin installed successfully."
                )
                installer.close_after_success()
                installer.window.close.assert_called_once()

    def test_enter_confirms_once_and_never_cancels_running_install(self):
        for key in (
            window_module.Gdk.KEY_Return,
            window_module.Gdk.KEY_KP_Enter,
            window_module.Gdk.KEY_ISO_Enter,
        ):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as directory:
                installer = self.make_installer(directory)
                installer.cancel = Mock(wraps=installer.cancel)
                with patch.object(window_module.subprocess, "Popen") as popen, \
                     patch.object(window_module.GLib, "timeout_add"):
                    self.assertTrue(installer.on_key_pressed(None, key, 0, 0))
                    self.assertTrue(installer.running)
                    self.assertTrue(installer.on_key_pressed(None, key, 0, 0))
                    popen.assert_called_once()
                    installer.cancel.assert_not_called()
                    self.assertFalse(
                        installer.on_key_pressed(None, window_module.Gdk.KEY_space, 0, 0)
                    )
                    installer.cancel()
                    self.assertTrue(installer.cancelling)
                    self.assertEqual(popen.call_count, 2)

    def test_enter_in_web_app_name_still_moves_to_url(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            installer.name = Mock()
            installer.name.has_focus.return_value = True
            installer.confirm = Mock()
            self.assertFalse(installer.on_key_pressed(
                None, window_module.Gdk.KEY_Return, 0, 0
            ))
            installer.confirm.assert_not_called()
            installer.name.has_focus.return_value = False
            self.assertTrue(installer.on_key_pressed(
                None, window_module.Gdk.KEY_Return, 0, 0
            ))
            installer.confirm.assert_called_once()

    def test_running_phase_is_shown_in_popup(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Downloading packages…"
            }))
            self.assertTrue(installer.poll())
            installer.status.set_label.assert_called_with("Downloading packages…")
            installer.title.set_label.assert_called_with("Installing packages…")

    def test_popup_displays_only_names(self):
        self.assertEqual(
            window_module.format_names(["vlc", "firefox", "gimp"]),
            "vlc\nfirefox\ngimp",
        )

    def test_repo_sizes_are_shown_without_descriptions(self):
        text = window_module.format_package_sizes([{
            "name": "vlc", "download": "6.40 MiB",
            "installed_size": "38.0 MiB", "description": "Media player",
        }])
        self.assertIn("Archive 6.40 MiB · Disk 38.0 MiB", text)
        self.assertNotIn("Media player", text)
        self.assertIn("dependencies may use more space", text)

    def test_repo_download_bytes_fill_separate_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            installer.selection["category"] = "repo"
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Downloading packages…",
                "download_bytes": 512, "download_total": 2048,
                "download_files_done": 0, "download_files_total": 2,
                "download_source": "pacman",
            }))
            self.assertTrue(installer.poll())
            installer.download_bar.set_fraction.assert_called_with(0.25)
            installer.download_percent.set_label.assert_called_with("25%")
            self.assertIn("512 B / 2.0 KiB", installer.download_label.set_label.call_args.args[0])
            self.assertIn("Pacman download", installer.download_label.set_label.call_args.args[0])
            installer.percent_label.set_label.assert_called_with("—")
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Installing packages…",
                "download_bytes": 2048, "download_total": 2048,
                "download_files_done": 2, "download_files_total": 2,
                "download_source": "pacman",
            }))
            self.assertTrue(installer.poll())
            installer.download_bar.set_fraction.assert_called_with(1)
            installer.download_percent.set_label.assert_called_with("100%")

    def test_unreadable_staging_files_pulse_instead_of_claiming_zero_percent(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            installer.selection["category"] = "repo"
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Downloading packages…",
                "download_bytes": 0, "download_total": 8192,
                "download_files_done": 0, "download_files_total": 4,
            }))
            self.assertTrue(installer.poll())
            installer.download_bar.pulse.assert_called()
            installer.download_percent.set_label.assert_called_with("—")
            self.assertIn("Waiting for live transfer data",
                          installer.download_label.set_label.call_args.args[0])
            installer.count_label.set_label.assert_called_with("Install starts after downloads")

    def test_repo_install_counts_dependency_steps_when_installing(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            installer.selection["category"] = "repo"
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Installing protobuf…",
                "packages_done": 2, "packages_total": 4,
                "progress_done": 0, "progress_total": 1,
            }))
            self.assertTrue(installer.poll())
            installer.count_label.set_label.assert_called_with("Installed 2 of 4 packages")
            installer.percent_label.set_label.assert_called_with("50%")
            installer.progress.set_fraction.assert_called_with(0.5)
            installer.status_path.write_text(json.dumps({"status": "done"}))
            self.assertFalse(installer.poll())
            installer.count_label.set_label.assert_called_with("Installed 4 of 4 packages")

    def test_cached_download_stays_zero_and_never_claims_complete_transfer(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            installer.selection["category"] = "repo"
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
                installer.cancel()
                installer.status.set_label.assert_called_with(
                    "Pacman is running; wait for it to finish before closing."
                )
                self.assertEqual(window_module.Installer.on_close(installer), True)
            installer.cancel_button.set_sensitive.assert_called_with(False)
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Finishing package hooks…",
                "download_bytes": 0, "download_total": 0,
                "download_files_done": 0, "download_files_total": 0,
            }))
            self.assertTrue(installer.poll())
            installer.download_label.set_label.assert_called_with(
                "No download needed (already cached)"
            )
            installer.download_bar.set_visible.assert_called_with(False)
            installer.status.set_label.assert_called_with("Finishing package hooks…")
            installer.status_path.write_text(json.dumps({"status": "done"}))
            self.assertFalse(installer.poll())
            self.assertNotIn(
                "100%",
                [call.args[0] for call in installer.download_percent.set_label.call_args_list],
            )

    def test_aur_download_remains_indeterminate_until_build_finishes(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
                installer.status_path.write_text(json.dumps({
                    "status": "running", "message": "Building AUR packages…"
                }))
                self.assertTrue(installer.poll())
                installer.download_bar.pulse.assert_called()
                installer.download_percent.set_label.assert_called_with("—")
                installer.status_path.write_text(json.dumps({"status": "done"}))
                self.assertFalse(installer.poll())
                installer.download_bar.set_visible.assert_called_with(False)

    def test_popup_has_no_own_border_and_uses_theme_progress_color(self):
        for accent, surface, foreground, on_primary in (
            ("#B58FFF", "#000000", "#E8D8FF", "#000000"),
            ("#0969DA", "#FFFFFF", "#1F2328", "#FFFFFF"),
        ):
            with self.subTest(accent=accent):
                css = window_module.installer_css(
                    accent, surface, foreground, on_primary
                )
                self.assertIn(f"background-color: {surface}; color: {foreground};", css)
                self.assertIn("border: none; box-shadow: none;", css)
                self.assertIn(f"progressbar progress {{ background-color: {accent};", css)
                self.assertIn(
                    f"button.suggested-action {{ background-color: {accent};"
                    f" color: {on_primary};", css,
                )
                self.assertNotIn("border: 2px", css)

    def test_open_popup_follows_generated_shell_gtk_palette(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            installer.css_provider = Mock()
            installer.theme_file = Path(directory) / "noctalia.css"
            file = window_module.Gio.File.new_for_path(str(installer.theme_file))
            installer.theme_file.write_text(
                "@define-color accent_bg_color #B58FFF;\n"
                "@define-color accent_fg_color #000000;\n"
                "@define-color window_bg_color #000000;\n"
                "@define-color window_fg_color #E8D8FF;\n"
            )
            installer.on_theme_changed(
                None, file, None, window_module.Gio.FileMonitorEvent.CHANGES_DONE_HINT
            )
            css = installer.css_provider.load_from_data.call_args.args[0]
            self.assertIn("progressbar progress { background-color: #B58FFF;", css)
            self.assertIn("background-color: #000000; color: #E8D8FF;", css)
            installer.css_provider.reset_mock()
            installer.on_theme_changed(
                None, file, None, window_module.Gio.FileMonitorEvent.DELETED
            )
            installer.css_provider.load_from_data.assert_not_called()

    def test_reported_install_progress_fills_bar_and_counter(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            installer.names = ["vlc", "firefox", "gimp", "inkscape"]
            installer.progress_total = 4
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Installing packages…",
                "progress_done": 2, "progress_total": 4,
            }))
            self.assertTrue(installer.poll())
            installer.progress.set_fraction.assert_called_with(0.5)
            installer.count_label.set_label.assert_called_with("Installed 2 of 4 apps")
            installer.percent_label.set_label.assert_called_with("50%")
            installer.progress.reset_mock()
            self.assertTrue(installer.poll())
            installer.progress.pulse.assert_not_called()
            installer.status_path.write_text(json.dumps({"status": "done"}))
            self.assertFalse(installer.poll())
            installer.count_label.set_label.assert_called_with("Installed 4 of 4 apps")
            installer.percent_label.set_label.assert_called_with("100%")

    def test_unreported_download_progress_never_claims_a_percentage(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
            installer.status_path.write_text(json.dumps({
                "status": "running", "message": "Downloading packages…"
            }))
            self.assertTrue(installer.poll())
            installer.progress.pulse.assert_called()
            installer.progress.set_fraction.assert_called_once_with(0)
            installer.percent_label.set_label.assert_called_with("0%")

    def test_failed_operation_keeps_popup_open_with_error(self):
        with tempfile.TemporaryDirectory() as directory:
            installer = self.make_installer(directory)
            with patch.object(window_module.subprocess, "Popen"), \
                 patch.object(window_module.GLib, "timeout_add"):
                installer.confirm()
            installer.status_path.write_text(json.dumps({
                "status": "error", "message": "Authentication was cancelled"
            }))
            self.assertFalse(installer.poll())
            self.assertFalse(installer.running)
            installer.progress.set_visible.assert_called_with(False)
            installer.status.set_label.assert_called_with(
                "Operation failed: Authentication was cancelled"
            )
            installer.window.close.assert_not_called()
            installer.cancel_button.set_label.assert_called_with("Close")


if __name__ == "__main__":
    unittest.main()
