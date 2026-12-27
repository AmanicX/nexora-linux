"""No executable is run in these tests; Wine integration requires manual confirmation."""

import hashlib
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image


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
    def test_direct_open_remembers_runner_without_registering_a_shortcut(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"XDG_DATA_HOME": directory}):
            exe = Path(directory) / "My Game.exe"
            exe.write_bytes(b"MZ" + b"\x00" * 128)
            self.assertIsNone(backend.direct_choice(exe))
            with patch.object(backend, "detect_proton", return_value="/usr/bin/umu-run"), \
                 patch.object(backend, "proton_runtime_status", return_value={"ready": True}), \
                 patch.object(backend, "detect_wine", return_value="/usr/bin/wine"), \
                 patch.object(backend, "start_exe") as start:
                self.assertFalse(backend.open_known_exe(exe))
                backend.remember_direct_choice(exe, "proton")
                self.assertFalse(backend.open_known_exe(exe))  # Both runners; no default.
                backend.remember_direct_choice(exe, "proton", ask_shortcut=False)
                self.assertFalse(backend.open_known_exe(exe))  # Both runners; ask which one.
                backend.remember_direct_choice(
                    exe, "proton", default_runner=True,
                )
                self.assertEqual(backend.open_known_exe(exe), "offer")
                backend.remember_direct_choice(
                    exe, "proton", ask_shortcut=False, default_runner=True,
                )
                self.assertTrue(backend.open_known_exe(exe))
                self.assertEqual(start.call_count, 2)
                start.assert_called_with(
                    "/usr/bin/umu-run", backend.prefix_for_exe(exe), exe,
                    runner_kind="proton",
                )
            self.assertFalse((Path(directory) / "applications").exists())
            exe.write_bytes(b"MZ" + b"\x00" * 129)
            self.assertIsNone(backend.direct_choice(exe))
            self.assertFalse(backend.open_known_exe(exe))

    def test_shortcut_suppression_does_not_set_a_default_runner(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"XDG_DATA_HOME": directory}):
            exe = Path(directory) / "Tool.exe"
            exe.write_bytes(b"MZ")
            backend.remember_direct_choice(exe, "wine", ask_shortcut=False)
            with patch.object(backend, "detect_wine", return_value="/usr/bin/wine"), \
                 patch.object(backend, "detect_proton", return_value=None), \
                 patch.object(backend, "start_exe") as start:
                self.assertTrue(backend.open_known_exe(exe))
                start.assert_called_once()
                backend.remember_direct_choice(exe, "wine")
                self.assertEqual(backend.open_known_exe(exe), "offer")
            with patch.object(backend, "detect_wine", return_value="/usr/bin/wine"), \
                 patch.object(backend, "detect_proton", return_value="/usr/bin/umu-run"):
                self.assertFalse(backend.open_known_exe(exe))
            self.assertEqual(backend.direct_choice(exe)["default_runner"], False)

    def test_v320_direct_state_reoffers_shortcut_and_runner_choice(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"XDG_DATA_HOME": directory}):
            exe = Path(directory) / "Tool.exe"
            exe.write_bytes(b"MZ")
            backend.remember_direct_choice(exe, "wine", ask_shortcut=False)
            path = backend.direct_state_path(exe)
            data = json.loads(path.read_text())
            data.pop("ask_shortcut")
            data.pop("default_runner")
            path.write_text(json.dumps(data))
            self.assertEqual(backend.direct_choice(exe)["ask_shortcut"], True)
            self.assertEqual(backend.direct_choice(exe)["default_runner"], False)
            with patch.object(backend, "detect_wine", return_value="/usr/bin/wine"), \
                 patch.object(backend, "detect_proton", return_value="/usr/bin/umu-run"):
                self.assertFalse(backend.open_known_exe(exe))

    def test_never_ask_checkbox_only_suppresses_shortcut_offer(self):
        popup = window.Window.__new__(window.Window)
        popup.direct = True
        popup.direct_offer = True
        popup.both_runners = True
        popup.runner_mode = "wine"
        popup.exe = "/tmp/Tool.exe"
        popup.remember_runner = Mock()
        popup.remember_runner.get_active.return_value = False
        popup.status = Mock()
        with patch.object(window.backend, "remember_direct_choice") as remember:
            popup.shortcut_prompt_changed(Mock(get_active=Mock(return_value=True)))
            remember.assert_called_once_with(
                "/tmp/Tool.exe", "wine", ask_shortcut=False, default_runner=False,
            )
            remember.reset_mock()
            popup.shortcut_prompt_changed(Mock(get_active=Mock(return_value=False)))
            remember.assert_called_once_with(
                "/tmp/Tool.exe", "wine", ask_shortcut=True, default_runner=False,
            )

    def test_installer_scan_finds_only_new_app_inside_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / "prefix"
            program = prefix / "proton-prefix/drive_c/Program Files/My App"
            program.mkdir(parents=True)
            original = program / "old.exe"
            original.write_bytes(b"MZ")
            before = backend.installed_executables(prefix)
            (program / "My App.exe").write_bytes(b"MZ")
            (program / "uninstall.exe").write_bytes(b"MZ")
            (program / "outside.exe").symlink_to(original)
            self.assertEqual(backend.installed_candidates(prefix, before), [program / "My App.exe"])
            self.assertTrue(backend.is_installer("/tmp/MyAppSetup.exe"))
            self.assertFalse(backend.is_installer("/tmp/My App.exe"))

    def test_iconify_search_and_render_reject_unlisted_icons_and_redirects(self):
        with patch.object(backend, "iconify_request", return_value=json.dumps({
            "icons": ["simple-icons:firefox", "lucide:image", "other:restricted", "../bad"],
        }).encode()) as request:
            self.assertEqual(backend.search_icons("firefox"), [
                "simple-icons:firefox", "lucide:image",
            ])
            self.assertIn("prefixes=simple-icons%2Clucide", request.call_args.args[0])
        with self.assertRaises(ValueError):
            backend.fetch_icon("../etc/passwd")
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"XDG_CACHE_HOME": directory}):
            image = Image.new("RGBA", (32, 32), "blue")
            png = BytesIO()
            image.save(png, format="PNG")
            with patch.object(backend, "iconify_request", return_value=b'<svg xmlns="http://www.w3.org/2000/svg"/>'), \
                 patch.object(backend.shutil, "which", return_value="/usr/bin/rsvg-convert"), \
                 patch.object(backend.subprocess, "run",
                              return_value=SimpleNamespace(returncode=0, stdout=png.getvalue())) as convert:
                path = backend.fetch_icon("simple-icons:firefox")
            self.assertEqual(path.read_bytes(), png.getvalue())
            self.assertEqual(convert.call_args.kwargs["input"][:4], b"<svg")
        with self.assertRaises(ValueError):
            backend.IconifyNoRedirect().redirect_request(None, None, 302, "", {}, "http://localhost/")

    def test_direct_shortcut_uses_installed_exe_and_same_prefix(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"XDG_DATA_HOME": directory}):
            prefix = Path(directory) / "prefix"
            original = Path(directory) / "setup.exe"
            original.write_bytes(b"MZ")
            target = prefix / "drive_c/Program Files/Tool/Tool.exe"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"MZ")
            with patch.object(backend, "wine_env", return_value={}):
                entry = backend.save(target, "/usr/bin/wine", prefix, "Tool",
                                     runner_kind="wine", use_generic_icon=True)
            config = json.loads(next((Path(directory) / "nexora-winexe").glob("*.json")).read_text())
            self.assertEqual(config["exe"], str(target))
            self.assertEqual(config["prefix"], str(prefix))
            self.assertEqual(entry.read_text().split("Icon=")[1].splitlines()[0], "application-x-executable")
            # The /winexe remove mode uses this list for both plugin-created
            # and double-click-created launchers.
            listed = backend.managed_entries("tool")
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["name"], "Tool")
            backend.remove(listed[0]["id"])
            self.assertEqual(backend.managed_entries(), [])
            self.assertFalse(entry.exists())
            self.assertTrue(target.exists())
            self.assertTrue(prefix.exists())

    def test_installed_exe_reuses_the_setup_prefix_on_direct_open(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"XDG_DATA_HOME": directory}):
            root = backend.app_home() / "prefixes" / ("a" * 24)
            for suffix in ("drive_c/Program Files/Tool/Tool.exe",
                           "proton-prefix/drive_c/Program Files/Tool/Tool.exe"):
                target = root / suffix
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"MZ")
                self.assertEqual(backend.prefix_for_exe(target), root)

    def test_runner_install_never_waits_for_terminal_confirmation(self):
        for installer, binary, package in (
            (backend.install_proton, "detect_proton", "umu-launcher"),
            (backend.install_wine, "detect_wine", "wine"),
        ):
            with self.subTest(package=package), \
                 patch.object(backend, "is_arch", return_value=True), \
                 patch.object(backend.shutil, "which", return_value="/usr/bin/pkexec"), \
                 patch.object(backend, binary, return_value=f"/usr/bin/{package}"), \
                 patch.object(backend.subprocess, "run",
                              return_value=SimpleNamespace(returncode=0)) as run:
                self.assertEqual(installer(), f"/usr/bin/{package}")
                self.assertEqual(run.call_args.args[0], [
                    "pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", package,
                ])
                self.assertIs(run.call_args.kwargs["stdin"], backend.subprocess.DEVNULL)

    def test_proton_install_with_no_exe_can_open_runtime_download(self):
        popup = window.Window.__new__(window.Window)
        popup.runner_mode = "proton"
        popup.proton = None
        popup.wine = None
        popup.exe = None
        popup.status = Mock()
        popup.update = Mock()
        popup.work = lambda action, done: done(action(), None)
        with patch.object(window.backend, "install_proton", return_value="/usr/bin/umu-run"):
            popup.install_choice(Mock(choose_finish=Mock(return_value=1)), Mock(), "proton")
        self.assertEqual(popup.proton, "/usr/bin/umu-run")
        popup.open_proton_setup_popup = Mock()
        missing = {"ready": False, "estimated_mb": 700, "missing": ["GE-Proton"]}
        with patch.object(window.backend, "proton_runtime_status", return_value=missing), \
             patch.object(window.Gtk, "AlertDialog") as dialog:
            popup.install()
        popup.open_proton_setup_popup.assert_called_once_with(
            missing, "/usr/bin/umu-run", continue_to_test=False,
        )
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"XDG_DATA_HOME": directory}):
            self.assertEqual(
                popup.proton_setup_prefix(False),
                Path(directory) / "nexora-winexe/runtime-setup",
            )
        dialog.assert_not_called()
        popup._launch_test_run = Mock()
        popup.finish_proton_setup(Mock(), "/usr/bin/umu-run", False, None)
        popup._launch_test_run.assert_not_called()
        popup.status.set_label.assert_called_with(
            "Proton is ready. Choose an .exe whenever you want to add an app."
        )

    def test_proton_runtime_download_button_visible_without_exe(self):
        popup = window.Window.__new__(window.Window)
        popup.runner_mode = "proton"
        popup.proton = "/usr/bin/umu-run"
        popup.wine = None
        popup.exe = None
        popup.busy = False
        popup.tested = False
        popup.confirmed = False
        popup.recommended_reason = ""
        popup.setup = Mock()
        popup.test = Mock()
        popup.choose = Mock()
        popup.success = Mock()
        popup.name = Mock()
        popup.icon = Mock()
        popup.save = Mock()
        popup.runner_hint = Mock()
        popup.status = Mock()
        popup.runner_buttons = {"proton": Mock()}
        popup.generic_icon = Mock()
        popup.generic_icon.get_active.return_value = False
        popup.browse_icon_button = Mock()
        popup.search_icon_button = Mock()
        popup.skip = Mock()
        popup.target_box = Mock()
        with patch.object(window.backend, "proton_runtime_status", return_value={
            "ready": False, "estimated_mb": 700,
        }):
            popup.update()
        popup.setup.set_visible.assert_called_with(True)
        popup.setup.set_label.assert_called_with("Download Proton runtime (~700 MB)")
        popup.test.set_sensitive.assert_called_with(False)
        with patch.object(window.backend, "proton_runtime_status", return_value={
            "ready": True, "estimated_mb": 0,
        }):
            popup.update()
        popup.setup.set_visible.assert_called_with(False)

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

    def test_recommend_runner_auto_detects_light_wine_vs_heavy_proton(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            light = root / "notepad.exe"
            light.write_bytes(b"MZ" + b"\x00" * 128)
            kind, reason = backend.recommend_runner(light)
            self.assertEqual(kind, "wine")
            self.assertIn("Wine", reason)

            dx_exe = root / "shader_app.exe"
            dx_exe.write_bytes(b"MZ" + b"\x00" * 32 + b"d3d11.dll" + b"\x00" * 32)
            kind, reason = backend.recommend_runner(dx_exe)
            self.assertEqual(kind, "proton")
            self.assertIn("Proton", reason)

            unity_dir = root / "game"
            unity_dir.mkdir()
            (unity_dir / "UnityPlayer.dll").write_bytes(b"dll")
            unity_exe = unity_dir / "MyGame.exe"
            unity_exe.write_bytes(b"MZ")
            kind, reason = backend.recommend_runner(unity_exe)
            self.assertEqual(kind, "proton")
            self.assertIn("Proton", reason)

    def test_save_and_launch_standalone_proton_shortcut(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            exe = Path(tmp) / "Game.exe"
            exe.write_bytes(b"MZ")
            umu = Path(tmp) / "umu-run"
            umu.write_bytes(b"#!/bin/sh\n")
            prefix = Path(tmp) / "prefix"
            entry = backend.save(exe, umu, prefix, "Proton Game", runner_kind="proton")
            self.assertTrue(entry.is_file())
            cfg_file = next((Path(tmp) / "nexora-winexe").glob("*.json"))
            cfg = json.loads(cfg_file.read_text())
            self.assertEqual(cfg["runner_kind"], "proton")
            self.assertEqual(cfg["runner"], str(umu))
            self.assertTrue(cfg["proton_path"])
            with patch.object(backend.subprocess, "Popen") as popen:
                backend.launch(cfg_file.stem)
            popen.assert_called_once()
            args, kwargs = popen.call_args
            self.assertEqual(args[0], [str(umu), str(exe)])
            self.assertEqual(kwargs["env"]["WINEPREFIX"], str(prefix / "proton-prefix"))
            self.assertEqual(kwargs["env"]["GAMEID"], "0")
            self.assertEqual(kwargs["env"]["PROTONPATH"], cfg["proton_path"])

    def test_switching_wine_to_proton_preserves_and_shares_saves(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp, "USER": "tester"}):
            exe = Path(tmp) / "RPG.exe"
            exe.write_bytes(b"MZ")
            wine = Path(tmp) / "usr/bin/wine"
            wine.parent.mkdir(parents=True)
            wine.touch()
            (Path(tmp) / "usr/lib/wine").mkdir(parents=True)
            (wine.parent / "wineserver").touch()
            umu = Path(tmp) / "umu-run"
            umu.write_bytes(b"#!/bin/sh\n")

            prefix = backend.prefix_for_exe(exe)
            # Simulate pre-existing Wine saves in real (non-symlinked) folders.
            wine_doc = prefix / "drive_c/users/tester/Documents/RPG/save1.sav"
            wine_cfg = prefix / "drive_c/users/tester/AppData/Roaming/RPG/settings.ini"
            wine_doc.parent.mkdir(parents=True)
            wine_cfg.parent.mkdir(parents=True)
            wine_doc.write_text("level=42")
            wine_cfg.write_text("fullscreen=1")

            wine_entry = backend.save(exe, wine, prefix, "My RPG", runner_kind="wine")
            existing = backend.find_existing_for_exe(exe)
            self.assertIsNotNone(existing)
            self.assertEqual(existing["runner_kind"], "wine")
            self.assertEqual(backend.prefix_for_exe(exe), prefix)

            # Switch to Proton: Wine saves must migrate into shared-data and appear under steamuser.
            with patch.object(backend.subprocess, "Popen", return_value=Mock()):
                backend.start_exe(umu, prefix, exe, runner_kind="proton")

            proton_doc = prefix / "proton-prefix/drive_c/users/steamuser/Documents/RPG/save1.sav"
            proton_cfg = prefix / "proton-prefix/drive_c/users/steamuser/AppData/Roaming/RPG/settings.ini"
            self.assertEqual(proton_doc.read_text(), "level=42")
            self.assertEqual(proton_cfg.read_text(), "fullscreen=1")
            self.assertEqual(wine_doc.read_text(), "level=42")

            # New saves created while running under Proton are immediately visible to Wine too.
            proton_save = prefix / "proton-prefix/drive_c/users/steamuser/Saved Games/slot2.sav"
            proton_save.parent.mkdir(parents=True, exist_ok=True)
            proton_save.write_text("boss=defeated")
            wine_save = prefix / "drive_c/users/tester/Saved Games/slot2.sav"
            self.assertEqual(wine_save.read_text(), "boss=defeated")

            # Updating the launcher in place replaces the runner without creating duplicate entries.
            proton_entry = backend.save(
                exe, umu, prefix, "My RPG", runner_kind="proton", existing_id=existing["id"]
            )
            self.assertEqual(proton_entry, wine_entry)
            self.assertEqual(len(backend.managed_entries()), 1)
            self.assertEqual(backend.find_existing_for_exe(exe)["runner_kind"], "proton")

    def test_proton_runtime_status_detects_missing_and_installed_components(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}), \
             patch.object(backend, "detect_proton", return_value="/usr/bin/umu-run"):
            status = backend.proton_runtime_status()
            self.assertFalse(status["ready"])
            self.assertEqual(status["estimated_mb"], 700)
            self.assertTrue(any("GE-Proton" in item for item in status["missing"]))
            self.assertTrue(any("Steam Linux Runtime" in item for item in status["missing"]))

            # Install fake GE-Proton and steamrt4 markers.
            proton_dir = Path(tmp) / "Steam/compatibilitytools.d/GE-Proton11-17"
            proton_dir.mkdir(parents=True)
            (proton_dir / "proton").touch()
            rt_dir = Path(tmp) / "umu/steamrt4"
            rt_dir.mkdir(parents=True)
            (rt_dir / "_v2-entry-point").touch()

            ready_status = backend.proton_runtime_status()
            self.assertTrue(ready_status["ready"])
            self.assertEqual(ready_status["missing"], [])
            self.assertEqual(ready_status["estimated_mb"], 0)

    def test_setup_proton_runtime_emits_download_and_extract_progress(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            umu = Path(tmp) / "umu-run"
            umu.write_bytes(b"#!/bin/sh\n")
            proton_dir = Path(tmp) / "Steam/compatibilitytools.d/GE-Proton11-18"
            proton_dir.mkdir(parents=True)
            (proton_dir / "proton").touch()
            prefix = Path(tmp) / "prefix"
            fake_proc = Mock()
            fake_proc.stdout = iter([
                "INFO: Downloading steamrt4...\n",
                "INFO: steamrt4: SHA256 is OK\n",
                "INFO: Extracting steamrt4...\n",
            ])
            fake_proc.wait.return_value = 0
            updates = []
            with patch.object(backend.subprocess, "Popen", return_value=fake_proc):
                backend.setup_proton_runtime(
                    umu, prefix, on_progress=lambda stage, detail, frac: updates.append((stage, detail, frac))
                )
            stages = [s for s, _, _ in updates]
            self.assertTrue(any("steamrt4" in s and "Downloading" in s for s in stages))
            self.assertTrue(any("Verifying" in s for s in stages))
            self.assertTrue(any("Extracting" in s for s in stages))
            self.assertEqual(updates[-1][2], 1.0)

    def test_start_test_opens_proton_setup_popup_when_runtime_missing(self):
        popup = window.Window.__new__(window.Window)
        popup.runner_mode = "proton"
        popup.proton = "/usr/bin/umu-run"
        popup.wine = "/usr/bin/wine"
        popup.success = Mock()
        popup.open_proton_setup_popup = Mock()
        popup._launch_test_run = Mock()
        missing_rt = {"ready": False, "missing": ["GE-Proton (~500 MB)"], "estimated_mb": 500}
        with patch.object(window.backend, "proton_runtime_status", return_value=missing_rt):
            popup.start_test()
        popup.open_proton_setup_popup.assert_called_once_with(missing_rt, "/usr/bin/umu-run")
        popup._launch_test_run.assert_not_called()

    def test_setup_proton_runtime_retries_on_network_drop_and_keeps_cache(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"XDG_DATA_HOME": tmp, "XDG_CACHE_HOME": tmp}):
            umu = Path(tmp) / "umu-run"
            umu.write_bytes(b"#!/bin/sh\n")
            proton_dir = Path(tmp) / "Steam/compatibilitytools.d/GE-Proton11-18"
            proton_dir.mkdir(parents=True)
            (proton_dir / "proton").touch()
            prefix = Path(tmp) / "prefix"
            cache_part = Path(tmp) / "umu/steamrt4.tar.xz.parts"
            cache_part.parent.mkdir(parents=True)
            cache_part.write_bytes(b"partial-data")

            dropped = Mock()
            dropped.stdout = iter(["ERROR: network error\n"])
            dropped.wait.return_value = 1

            resumed = Mock()
            resumed.stdout = iter(["INFO: Found in cache, resuming...\n"])
            resumed.wait.return_value = 0

            with patch.object(backend.subprocess, "Popen", side_effect=[dropped, resumed]) as popen, \
                 patch.object(backend.time, "sleep"):
                backend.setup_proton_runtime(umu, prefix, max_retries=3)

            self.assertEqual(popen.call_count, 2)
            # Network-drop retry preserves partial cache so umu-run resumes instead of restarting.
            self.assertTrue(cache_part.exists())

    def test_download_ge_proton_bypasses_github_api_and_verifies_sha512(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"XDG_DATA_HOME": tmp, "XDG_CACHE_HOME": tmp}):
            buf = BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for rel, data in (
                    ("GE-Proton11-18/proton", b"#!/usr/bin/env python3\n"),
                    ("GE-Proton11-18/toolmanifest.vdf", b'"manifest"\n{}\n'),
                ):
                    info = tarfile.TarInfo(name=rel)
                    info.size = len(data)
                    tar.addfile(info, BytesIO(data))
            tar_bytes = buf.getvalue()
            digest = hashlib.sha512(tar_bytes).hexdigest()
            sum_bytes = f"{digest}  GE-Proton11-18.tar.gz\n".encode("utf-8")

            requested_urls = []

            class FakeResp:
                def __init__(self, url, data, status=200, headers=None):
                    self._url = url
                    self._stream = BytesIO(data)
                    self.status = status
                    self.headers = headers or {"Content-Length": str(len(data))}

                def geturl(self):
                    return self._url

                def read(self, size=-1):
                    return self._stream.read(size)

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            def fake_urlopen(req, timeout=20):
                url = req.full_url
                requested_urls.append(url)
                self.assertNotIn("api.github.com", url)
                if url.endswith("/releases/latest"):
                    return FakeResp(
                        "https://github.com/GloriousEggroll/proton-ge-custom/releases/tag/GE-Proton11-18",
                        b"",
                    )
                if url.endswith("GE-Proton11-18.sha512sum"):
                    return FakeResp(url, sum_bytes)
                if url.endswith("GE-Proton11-18.tar.gz"):
                    return FakeResp(url, tar_bytes)
                raise AssertionError(f"Unexpected URL: {url}")

            progress_events = []
            with patch.object(backend.urllib.request, "urlopen", side_effect=fake_urlopen):
                installed = backend.download_ge_proton(
                    on_progress=lambda stage, detail, frac: progress_events.append((stage, detail, frac))
                )

            expected_dir = Path(tmp) / "Steam/compatibilitytools.d/GE-Proton11-18"
            self.assertEqual(Path(installed), expected_dir.resolve())
            self.assertTrue((expected_dir / "proton").is_file())
            self.assertTrue((expected_dir / "toolmanifest.vdf").is_file())
            self.assertEqual(backend.detect_proton_path(), str(expected_dir.resolve()))
            self.assertTrue(any("Downloading GE-Proton11-18.tar.gz" in s for s, _, _ in progress_events))
            self.assertTrue(any("Extracting GE-Proton11-18.tar.gz" in s for s, _, _ in progress_events))

    def test_setup_proton_runtime_treats_createprefix_shellexecute_exit_1_as_success(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}), \
             patch.object(backend, "detect_proton", return_value=str(Path(tmp) / "umu-run")):
            umu = Path(tmp) / "umu-run"
            umu.write_bytes(b"#!/bin/sh\n")
            proton_dir = Path(tmp) / "Steam/compatibilitytools.d/GE-Proton11-18"
            proton_dir.mkdir(parents=True)
            (proton_dir / "proton").touch()
            rt_dir = Path(tmp) / "umu/steamrt4"
            rt_dir.mkdir(parents=True)
            (rt_dir / "_v2-entry-point").touch()

            fake_proc = Mock()
            fake_proc.stdout = iter([
                "Application could not be started, or no application associated with the specified file.\n",
                "ShellExecuteEx failed: File not found.\n",
            ])
            fake_proc.wait.return_value = 1

            with patch.object(backend.subprocess, "Popen", return_value=fake_proc):
                result = backend.setup_proton_runtime(umu, Path(tmp) / "prefix")
            self.assertEqual(result, str(proton_dir.resolve()))

    def test_updating_legacy_eva_launcher_replaces_old_shortcut(self):
        popup = window.Window.__new__(window.Window)
        popup.tested = True
        popup.confirmed = True
        popup.exe = "/tmp/game.exe"
        popup.proton = "/usr/bin/umu-run"
        popup.runner_mode = "proton"
        popup.prefix = "/tmp/prefix"
        popup.existing_entry = {"id": "a" * 32, "legacy": True, "name": "Legacy Game", "runner_kind": "wine"}
        popup.status = Mock()
        popup.window = Mock()
        popup.save = Mock()
        popup.name = Mock()
        popup.name.get_text.return_value = "Legacy Game"
        popup.icon = Mock()
        popup.icon.get_text.return_value = ""
        popup.update = Mock()
        popup.work = lambda action, done: done(action(), None)
        with patch.object(window.backend, "save", return_value=Path("/tmp/new.desktop")) as save_mock, \
             patch.object(window.backend, "remove") as remove_mock:
            popup.create()
        save_mock.assert_called_once()
        remove_mock.assert_called_once_with("legacy:" + "a" * 32)
        popup.window.close.assert_called_once_with()

    def test_proton_env_unsets_umu_zenity_zero_and_recovers_missing_proton_dir(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"XDG_DATA_HOME": tmp, "UMU_ZENITY": "0"}):
            umu = Path(tmp) / "umu-run"
            umu.write_bytes(b"#!/bin/sh\n")
            env = backend.proton_env(umu, Path(tmp) / "pfx", proton_path="/nonexistent/GE-Proton9-1")
            self.assertNotIn("UMU_ZENITY", env)
            self.assertEqual(env["PROTONPATH"], "GE-Proton")


if __name__ == "__main__":
    unittest.main()
