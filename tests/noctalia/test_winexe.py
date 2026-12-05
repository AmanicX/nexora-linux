"""No executable is run in these tests; Wine integration requires manual confirmation."""

import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


BACKEND_PATH = (
    Path(__file__).resolve().parents[2]
    / "configs/noctalia/plugins/apex/winexe/backend.py"
)
spec = importlib.util.spec_from_file_location("winexe_backend", BACKEND_PATH)
backend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)
portal_spec = importlib.util.spec_from_file_location(
    "winexe_portal_chooser", BACKEND_PATH.with_name("portal_chooser.py")
)
portal_chooser = importlib.util.module_from_spec(portal_spec)
portal_spec.loader.exec_module(portal_chooser)
window_spec = importlib.util.spec_from_file_location("winexe_window", BACKEND_PATH.with_name("window.py"))
window = importlib.util.module_from_spec(window_spec)
with patch.dict(sys.modules, {"backend": backend, "portal_chooser": portal_chooser}):
    window_spec.loader.exec_module(window)


class WinexeTests(unittest.TestCase):
    def test_detect_existing_user_local_wine(self):
        wine = backend.detect_wine()
        # An installed runner is selected even when /usr/bin/wine is missing.
        if Path.home().joinpath(".local/opt/wine-11.23/usr/bin/wine").exists():
            self.assertEqual(wine, str(Path.home() / ".local/opt/wine-11.23/usr/bin/wine"))

    def test_name_and_exe_validation(self):
        self.assertEqual(backend.suggested_name("/tmp/My_App-v2.exe"), "My App v2")
        with tempfile.TemporaryDirectory() as tmp:
            invalid = Path(tmp) / "fake.txt"
            invalid.write_bytes(b"data")
            with self.assertRaises(ValueError):
                backend.check_exe(invalid)

    def test_save_only_after_explicit_call_and_persistent_paths(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            exe = Path(tmp) / 'Test "100%".exe'
            exe.write_bytes(b"MZ")
            wine = Path(tmp) / "usr/bin/wine"
            wine.parent.mkdir(parents=True)
            (Path(tmp) / "usr/lib/wine").mkdir(parents=True)
            (wine.parent / "wineserver").touch()
            wine.write_bytes(b"runner")
            prefix = Path(tmp) / "prefix"
            self.assertFalse(list((Path(tmp) / "applications").glob("*.desktop")) if (Path(tmp) / "applications").exists() else [])
            entry = backend.save(exe, wine, prefix, "My App")
            contents = entry.read_text()
            self.assertIn("Name=My App\n", contents)
            self.assertIn("--launch", contents)
            self.assertIn("X-Nexora-Winexe=true", contents)
            self.assertNotIn(str(exe), contents)
            config = json.loads(next((Path(tmp) / "nexora-winexe").glob("*.json")).read_text())
            self.assertEqual(config["exe"], str(exe))
            self.assertEqual(config["prefix"], str(prefix))
            self.assertEqual(config["wine"], str(wine))
            self.assertTrue((Path(tmp) / "nexora-winexe/backend.py").exists())

    def test_invalid_name_never_creates_entry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            exe = Path(tmp) / "game.exe"
            wine = Path(tmp) / "usr/bin/wine"
            wine.parent.mkdir(parents=True)
            (Path(tmp) / "usr/lib/wine").mkdir(parents=True)
            (wine.parent / "wineserver").touch()
            exe.touch()
            wine.touch()
            with self.assertRaises(ValueError):
                backend.save(exe, wine, Path(tmp) / "prefix", "Bad\nName")
            self.assertFalse((Path(tmp) / "applications").exists())

    def test_remove_only_managed_shortcut_and_keeps_exe_and_wine_data(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            exe = Path(tmp) / "game.exe"
            exe.write_bytes(b"MZ")
            wine = Path(tmp) / "usr/bin/wine"
            wine.parent.mkdir(parents=True)
            wine.touch()
            (Path(tmp) / "usr/lib/wine").mkdir(parents=True)
            (wine.parent / "wineserver").touch()
            prefix = Path(tmp) / "prefix"
            prefix.mkdir()
            (prefix / "save.dat").write_text("saved")
            entry = backend.save(exe, wine, prefix, "Test Game")
            found = backend.managed_entries("test")
            self.assertEqual(len(found), 1)
            identifier = found[0]["id"]
            backend.remove(identifier)
            self.assertFalse(entry.exists())
            self.assertFalse((Path(tmp) / "nexora-winexe" / f"{identifier}.json").exists())
            self.assertEqual(backend.managed_entries(), [])
            self.assertTrue(exe.exists())
            self.assertEqual((prefix / "save.dat").read_text(), "saved")

    def test_legacy_eva_shortcut_is_removable_without_deleting_wine_data(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            root = Path(tmp)
            identifier = "a" * 32
            (root / "eva-winexe").mkdir()
            (root / "applications").mkdir()
            (root / "eva-winexe" / f"{identifier}.json").write_text("{}")
            entry = root / "applications" / f"eva-winexe-{identifier}.desktop"
            entry.write_text("[Desktop Entry]\nName=Old game\nX-Eva-Winexe=true\n")
            saved_game = root / "game.exe"
            saved_game.write_bytes(b"MZ")
            self.assertEqual(backend.managed_entries(), [{"id": f"legacy:{identifier}", "name": "Old game"}])
            backend.remove(f"legacy:{identifier}")
            self.assertFalse(entry.exists())
            self.assertTrue(saved_game.exists())

    def test_remove_rejects_unmanaged_entries_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            identifier = "a" * 32
            root = Path(tmp)
            (root / "nexora-winexe").mkdir()
            (root / "nexora-winexe" / f"{identifier}.json").write_text("{}")
            (root / "applications").mkdir()
            entry = root / "applications" / f"nexora-winexe-{identifier}.desktop"
            entry.write_text("[Desktop Entry]\nName=Other app\n")
            self.assertEqual(backend.managed_entries(), [])
            with self.assertRaises(ValueError):
                backend.remove(identifier)
            self.assertTrue(entry.exists())
            entry.unlink()
            entry.symlink_to(root / "nexora-winexe" / f"{identifier}.json")
            with self.assertRaises(ValueError):
                backend.remove(identifier)
            self.assertTrue(entry.is_symlink())

    def test_launch_rejects_arbitrary_config_paths(self):
        with self.assertRaises(ValueError):
            backend.launch("../settings")

    def test_desktop_quoting_escapes_field_codes(self):
        self.assertEqual(backend.desktop_quote('/tmp/My "100%" $app'), '"/tmp/My \\"100%%\\" \\$app"')

    def test_file_picker_uses_portal_with_executable_filter(self):
        bus = Mock()
        bus.call_finish.return_value = portal_chooser.GLib.Variant("(o)", ("/org/freedesktop/portal/desktop/request/1/eva_1",))
        bus.signal_subscribe.return_value = 1
        chosen = []
        with patch.object(portal_chooser.Gio, "bus_get_sync", return_value=bus):
            portal_chooser.choose_file(
                "Choose Windows executable", ["*.exe", "*.EXE"],
                lambda path, error: chosen.append((path, error)),
            )
        args = bus.call.call_args.args
        self.assertEqual(args[2:4], ("org.freedesktop.portal.FileChooser", "OpenFile"))
        self.assertEqual(args[4].unpack()[2]["filters"],
                         [("Supported files", [(0, "*.exe"), (0, "*.EXE")])])
        bus.call.call_args.args[-1](bus, Mock())
        signal_callback = bus.signal_subscribe.call_args.args[-1]
        signal_callback(
            bus, "", "", "", "", portal_chooser.GLib.Variant(
                "(ua{sv})", (0, {"uris": portal_chooser.GLib.Variant("as", ["file:///tmp/game.exe"])}),
            ),
        )
        self.assertEqual(chosen, [("/tmp/game.exe", None)])

    def test_niri_routes_file_chooser_to_luciole_without_replacing_other_portals(self):
        config = (
            BACKEND_PATH.parents[4] / "xdg-desktop-portal/niri-portals.conf"
        ).read_text()
        self.assertIn("org.freedesktop.impl.portal.FileChooser=luciole;gtk;", config)
        self.assertIn("default=gnome;gtk;", config)

    def test_test_run_uses_persisted_prefix_and_working_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "game.exe"
            exe.touch()
            wine = Path(tmp) / "usr/bin/wine"
            wine.parent.mkdir(parents=True)
            wine.touch()
            (Path(tmp) / "usr/lib/wine").mkdir(parents=True)
            (wine.parent / "wineserver").touch()
            prefix = Path(tmp) / "isolated"
            with patch.object(backend.subprocess, "Popen", return_value=Mock()) as popen:
                backend.start_exe(wine, prefix, exe)
            args, kwargs = popen.call_args
            self.assertEqual(args[0], [str(wine), str(exe)])
            self.assertEqual(kwargs["cwd"], str(exe.parent))
            self.assertEqual(kwargs["env"]["WINEPREFIX"], str(prefix))
            self.assertEqual(kwargs["env"]["WINEDLLPATH"], str(Path(tmp) / "usr/lib/wine"))

    def test_success_finishes_popup_instead_of_leaving_empty_window(self):
        popup = window.Window.__new__(window.Window)
        popup.tested = True
        popup.confirmed = True
        popup.exe = "/tmp/game.exe"
        popup.wine = "/tmp/wine"
        popup.prefix = "/tmp/prefix"
        popup.status = Mock()
        popup.window = Mock()
        popup.save = Mock()
        popup.name = Mock()
        popup.name.get_text.return_value = "Test Game"
        popup.icon = Mock()
        popup.icon.get_text.return_value = ""
        popup.update = Mock()
        popup.work = lambda action, done: done(action(), None)
        with patch.object(window.backend, "save", return_value=Path("/tmp/test.desktop")):
            popup.create()
        popup.window.close.assert_called_once_with()

    def test_failed_save_keeps_popup_open_for_retry(self):
        popup = window.Window.__new__(window.Window)
        popup.tested = True
        popup.confirmed = True
        popup.exe = "/tmp/game.exe"
        popup.wine = "/tmp/wine"
        popup.prefix = "/tmp/prefix"
        popup.status = Mock()
        popup.window = Mock()
        popup.save = Mock()
        popup.name = Mock()
        popup.name.get_text.return_value = "Test Game"
        popup.icon = Mock()
        popup.icon.get_text.return_value = ""
        popup.update = Mock()
        popup.work = lambda action, done: done(None, "No disk space")
        popup.create()
        popup.window.close.assert_not_called()
        popup.status.set_label.assert_any_call("Could not create launcher: No disk space")

    def test_remove_success_finishes_popup(self):
        popup = window.Window.__new__(window.Window)
        popup.window = Mock()
        popup.status = Mock()
        popup.remove_button = Mock()
        with patch.object(window.backend, "remove"), \
             patch.object(window.threading, "Thread",
                          side_effect=lambda target, daemon: SimpleNamespace(start=target)), \
             patch.object(window.GLib, "idle_add", side_effect=lambda callback, error: callback(error)):
            popup.remove_launcher(None, "a" * 32)
        popup.window.close.assert_called_once_with()

    def test_remove_failure_keeps_popup_open(self):
        popup = window.Window.__new__(window.Window)
        popup.window = Mock()
        popup.status = Mock()
        popup.remove_button = Mock()
        with patch.object(window.backend, "remove", side_effect=ValueError("Unmanaged")), \
             patch.object(window.threading, "Thread",
                          side_effect=lambda target, daemon: SimpleNamespace(start=target)), \
             patch.object(window.GLib, "idle_add", side_effect=lambda callback, error: callback(error)):
            popup.remove_launcher(None, "a" * 32)
        popup.window.close.assert_not_called()
        popup.status.set_label.assert_any_call("Could not remove launcher: Unmanaged")
        popup.remove_button.set_sensitive.assert_called_with(True)


if __name__ == "__main__":
    unittest.main()
