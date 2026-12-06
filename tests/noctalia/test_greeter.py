"""Read-only greeter preview must never modify the installed login theme."""

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import subprocess

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "configs/noctalia/plugins/apex/greeter/backend.py"
SPEC = importlib.util.spec_from_file_location("eva_greeter_backend", FILE)
backend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backend)
WINDOW_SPEC = importlib.util.spec_from_file_location(
    "eva_greeter_window", FILE.with_name("select_window.py"),
)
window = importlib.util.module_from_spec(WINDOW_SPEC)
WINDOW_SPEC.loader.exec_module(window)


class PreviewTests(unittest.TestCase):
    def test_six_curated_presets_are_listed_with_theme_and_wallpaper_rules(self):
        with patch.object(backend, "THEME", ROOT / "themes/sddm/silent"):
            rows = backend.rows()
        self.assertEqual(len(rows), 6)
        by_name = {row["name"]: row["subtitle"] for row in rows}
        self.assertEqual(set(by_name), {"default", "default-left", "default-right", "rei", "ken", "silvia"})
        for name in ("ken", "rei", "silvia"):
            self.assertIn("Animated greeter", by_name[name])
            self.assertIn("Optional shell color match", by_name[name])
        for name in ("default", "default-left", "default-right"):
            self.assertIn("Nexora Shell theme", by_name[name])
            self.assertNotIn("Optional shell color match", by_name[name])

    def test_preview_uses_isolated_metadata_and_rejects_unknown_presets(self):
        with tempfile.TemporaryDirectory() as directory:
            theme = Path(directory) / "theme"
            (theme / "configs").mkdir(parents=True)
            (theme / "metadata.desktop").write_text(
                "[SddmGreeterTheme]\nConfigFile=configs/default.conf\n"
            )
            (theme / "configs/default.conf").write_text("[General]\n")
            (theme / "configs/silvia.conf").write_text("[General]\n")
            with patch.object(backend, "THEME", theme):
                with self.assertRaisesRegex(ValueError, "Unknown"):
                    backend.preview("../unsafe")
                with patch.object(backend.subprocess, "Popen") as popen:
                    with patch.object(backend.tempfile, "mkdtemp", return_value=str(Path(directory) / "isolated")):
                        (Path(directory) / "isolated").mkdir()
                        backend.preview("silvia")
                    args = popen.call_args.args[0]
                    self.assertEqual(args[:3], ["sddm-greeter-qt6", "--test-mode", "--theme"])
                    self.assertIs(popen.call_args.kwargs["stdout"], subprocess.DEVNULL)
                    self.assertIs(popen.call_args.kwargs["stderr"], subprocess.DEVNULL)
                    isolated = Path(args[3])
                    self.assertIn("ConfigFile=configs/silvia.conf", (isolated / "metadata.desktop").read_text())
                    self.assertIn("ConfigFile=configs/default.conf", (theme / "metadata.desktop").read_text())
                    self.assertTrue((isolated / "configs/silvia.conf").is_file())

    def test_nonanimated_preview_uses_current_wallpaper_without_changing_source(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            theme = root / "theme"
            (theme / "configs").mkdir(parents=True)
            (theme / "backgrounds").mkdir()
            (theme / "metadata.desktop").write_text("ConfigFile=configs/default.conf\n")
            (theme / "backgrounds/nexora-wallpaper.jpg").write_bytes(b"installed background")
            source = ('[LockScreen]\nbackground = ""\nuse-background-color = true\n'
                      'background-color = "#000000"\n'
                      '[LockScreen.Clock]\ncolor = "#FFFFFF"\n'
                      '[LoginScreen]\nbackground = ""\nuse-background-color = true\n'
                      'background-color = "#000000"\n')
            (theme / "configs/default.conf").write_text(source)
            wallpaper = root / "current.png"
            Image.new("RGB", (4, 3), "red").save(wallpaper)
            isolated = root / "isolated"
            isolated.mkdir()
            palette = {
                "primary": "#D95757", "on_primary": "#0B0E14", "secondary": "#E6B450",
                "error": "#AAD94C", "surface": "#0B0E14", "on_surface": "#D1D1C7",
                "surface_container": "#1E222A", "on_surface_variant": "#8E959E",
                "outline_variant": "#565B66",
            }
            with patch.object(backend, "THEME", theme), \
                 patch.object(backend, "current_wallpaper", return_value=str(wallpaper)), \
                 patch.object(backend, "current_palette", return_value=palette), \
                 patch.object(backend.tempfile, "mkdtemp", return_value=str(isolated)), \
                 patch.object(backend.subprocess, "Popen"):
                backend.preview("default")
            config = (isolated / "configs/default.conf").read_text()
            self.assertEqual(config.count('background = "nexora-wallpaper.jpg"'), 2)
            self.assertEqual(config.count("use-background-color = false"), 2)
            self.assertIn('color = "#D95757"', config)
            self.assertIn('background-color = "#0B0E14"', config)
            with Image.open(isolated / "backgrounds/nexora-wallpaper.jpg") as preview:
                self.assertEqual(preview.format, "JPEG")
                self.assertEqual(preview.getpixel((0, 0)), (254, 0, 0))
            self.assertEqual((theme / "configs/default.conf").read_text(), source)
            self.assertEqual((theme / "backgrounds/nexora-wallpaper.jpg").read_bytes(), b"installed background")

    def test_wallpaper_unavailable_does_not_start_preview(self):
        with tempfile.TemporaryDirectory() as directory:
            theme = Path(directory) / "theme"
            (theme / "configs").mkdir(parents=True)
            (theme / "backgrounds").mkdir()
            (theme / "metadata.desktop").write_text("ConfigFile=configs/default.conf\n")
            (theme / "configs/default.conf").write_text(
                '[LockScreen]\nbackground = "old.jpg"\nuse-background-color = false\n'
                '[LoginScreen]\nbackground = "old.jpg"\nuse-background-color = false\n'
            )
            with patch.object(backend, "THEME", theme), \
                 patch.object(backend, "current_wallpaper", side_effect=ValueError("missing")), \
                 patch.object(backend.subprocess, "Popen") as popen:
                with self.assertRaisesRegex(ValueError, "missing"):
                    backend.preview("default")
                popen.assert_not_called()

    def test_palette_is_only_offered_for_animated_presets(self):
        with patch.object(backend, "THEME", ROOT / "themes/sddm/silent"):
            self.assertIsNone(backend.closest_palette("default"))
            self.assertIsNone(backend.closest_palette("default-left"))
            self.assertIsNone(backend.closest_palette("default-right"))
            self.assertIsNone(backend.closest_palette("gruvbox"))
            self.assertIsNone(backend.closest_palette("../unsafe"))
            with tempfile.TemporaryDirectory() as directory:
                palette = Path(directory) / "Sample%20Colors.json"
                palette.write_text('{"dark":{"surface":"#000000","on_surface":"#C3C6FB"},"light":{"surface":"#FFFFFF","on_surface":"#000000"}}')
                with patch.object(backend, "PALETTES", Path(directory)):
                    self.assertEqual(backend.closest_palette("rei"), "Sample Colors")
                    self.assertEqual(backend.closest_palette("ken"), "Sample Colors")
                    self.assertEqual(backend.closest_palette("silvia"), "Sample Colors")

    def test_apply_never_changes_anything_before_privileged_confirmation(self):
        with patch.object(backend, "THEME", ROOT / "themes/sddm/silent"):
            with patch.object(backend, "selector_ready", return_value=True), \
                 patch.object(backend.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    backend.apply("../../etc/shadow")
                run.assert_not_called()
                with patch.object(backend, "closest_palette", return_value="Sample Colors"):
                    self.assertEqual(backend.apply("rei", True), [])
                self.assertEqual(run.call_args_list[0].args[0],
                                 ["pkexec", backend.SELECTOR, "rei"])
                self.assertEqual(run.call_args_list[1].args[0],
                                 ["noctalia", "msg", "wallpaper-set",
                                  str(backend.THEME / "backgrounds/rei.png")])
                self.assertEqual(run.call_args_list[-1].args[0],
                                 ["noctalia", "msg", "color-scheme-set",
                                  "community", "Sample Colors"])
                run.reset_mock()
                self.assertEqual(backend.apply("silvia"), [])
                self.assertEqual(run.call_args_list[1].args[0],
                                 ["noctalia", "msg", "wallpaper-set",
                                  str(backend.THEME / "backgrounds/silvia.png")])
                self.assertFalse(any("color-scheme-set" in call.args[0] for call in run.call_args_list))

    def test_refused_privilege_stops_all_further_changes(self):
        with patch.object(backend, "THEME", ROOT / "themes/sddm/silent"):
            with patch.object(backend, "selector_ready", return_value=True), \
                 patch.object(backend.subprocess, "run",
                              side_effect=subprocess.CalledProcessError(1, "pkexec")) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    backend.apply("rei")
                self.assertEqual(run.call_count, 1)

    def test_missing_selector_is_reported_before_any_changes(self):
        with patch.object(backend, "THEME", ROOT / "themes/sddm/silent"), \
             patch.object(backend, "selector_ready", return_value=False), \
             patch.object(backend.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "not installed"):
                backend.apply("rei", True)
            run.assert_not_called()


class SelectionWindowTests(unittest.TestCase):
    def setUp(self):
        self.selection = window.Selection.__new__(window.Selection)
        self.selection.name = "everforest"
        self.selection.window = Mock()
        self.selection.status = Mock()
        self.selection.confirm = Mock()

    def test_success_closes_window_on_main_thread(self):
        with patch.object(window.backend, "apply", return_value=[]), \
             patch.object(window.GLib, "idle_add") as idle:
            self.selection.work(True)
        idle.assert_called_once_with(self.selection.window.close)
        self.selection.status.set_label.assert_not_called()

    def test_partial_failure_stays_open_and_explains_error(self):
        with patch.object(window.backend, "apply", return_value=["Noctalia colors"]), \
             patch.object(window.GLib, "idle_add") as idle:
            self.selection.work(True)
        self.assertEqual(idle.call_count, 2)
        idle.assert_any_call(self.selection.status.set_label,
                             "Greeter applied. Could not update: Noctalia colors")
        idle.assert_any_call(self.selection.confirm.set_sensitive, True)
        self.selection.window.close.assert_not_called()

    def test_apply_failure_stays_open(self):
        with patch.object(window.backend, "apply", side_effect=ValueError("denied")), \
             patch.object(window.GLib, "idle_add") as idle:
            self.selection.work(False)
        idle.assert_any_call(self.selection.status.set_label, "Selection failed: denied")
        self.selection.window.close.assert_not_called()


if __name__ == "__main__":
    unittest.main()
