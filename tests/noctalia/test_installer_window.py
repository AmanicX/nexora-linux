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
