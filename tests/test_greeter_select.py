"""The privileged selector must only update its fixed Eva preset."""

import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
api = runpy.run_path(str(ROOT / "bin/nexora-greeter-select"))


class GreeterSelectionTests(unittest.TestCase):
    def test_six_curated_presets_are_explicitly_allowlisted(self):
        expected = frozenset({"default", "default-left", "default-right", "ken", "rei", "silvia"})
        self.assertEqual(api["PRESETS"], expected)
        for name in expected:
            self.assertTrue((ROOT / "themes/sddm/silent/configs" / f"{name}.conf").is_file())

    def test_all_bundled_configs_render_without_losing_animation(self):
        configs = ROOT / "themes/sddm/silent/configs"
        for name in api["PRESETS"]:
            with self.subTest(name=name):
                original = (configs / f"{name}.conf").read_text()
                rendered = api["render_preset"](original, name)
                if name in api["ANIMATED"]:
                    self.assertEqual(rendered, original)
                    self.assertEqual(rendered.count(f'background = "{name}.mp4"'), 2)
                else:
                    self.assertEqual(rendered.count('background = "nexora-wallpaper.jpg"'), 2)
                    self.assertEqual(rendered.count("use-background-color = false"), 2)

    def test_wallpaper_overrides_both_backgrounds_except_animated(self):
        original = (
            '[LockScreen]\nbackground = "original.mp4"\nuse-background-color = true\n'
            '[LoginScreen]\nbackground = "original.mp4"\nuse-background-color = true\n'
        )
        selected = api["render_preset"](original, "default-left")
        self.assertEqual(selected.count('background = "nexora-wallpaper.jpg"'), 2)
        self.assertEqual(selected.count("use-background-color = false"), 2)
        for name in api["ANIMATED"]:
            animated = original.replace("original.mp4", f"{name}.mp4")
            self.assertEqual(api["render_preset"](animated, name), animated)
            with self.assertRaises(ValueError):
                api["render_preset"](original, name)
        with self.assertRaises(ValueError):
            api["render_preset"]("[LockScreen]\n", "default")

    def test_selection_never_changes_source_or_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            theme = Path(directory)
            configs = theme / "configs"
            configs.mkdir()
            metadata = theme / "metadata.desktop"
            metadata.write_text("ConfigFile=configs/nexora.conf\n")
            original = (
                '[LockScreen]\nbackground = "old.jpg"\nuse-background-color = true\n'
                '[LoginScreen]\nbackground = "old.jpg"\nuse-background-color = true\n'
            )
            (configs / "default.conf").write_text(original)
            (configs / "nexora.conf").write_text("before")
            (configs / "eva.conf").write_text("previous")
            selector = api["select"]
            with patch.dict(selector.__globals__, {"THEME": theme, "require_trusted": lambda _: None}):
                with self.assertRaises(ValueError):
                    selector("../../etc/shadow")
                self.assertEqual((configs / "eva.conf").read_text(), "previous")
                selector("default")
            self.assertEqual((configs / "default.conf").read_text(), original)
            self.assertEqual(metadata.read_text(), "ConfigFile=configs/nexora.conf\n")
            self.assertIn('background = "nexora-wallpaper.jpg"', (configs / "nexora.conf").read_text())
            self.assertEqual((configs / "eva.conf").read_text(), "previous")
            self.assertEqual(os.stat(configs / "nexora.conf").st_mode & 0o777, 0o644)

    def test_refuses_unexpected_greeter_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            theme = Path(directory)
            configs = theme / "configs"
            configs.mkdir()
            (theme / "metadata.desktop").write_text("ConfigFile=configs/default.conf\n")
            (configs / "default.conf").write_text("untouched")
            (configs / "eva.conf").write_text("previous")
            selector = api["select"]
            with patch.dict(selector.__globals__, {"THEME": theme, "require_trusted": lambda _: None}):
                with self.assertRaisesRegex(ValueError, "not active"):
                    selector("default")
            self.assertEqual((configs / "eva.conf").read_text(), "previous")


if __name__ == "__main__":
    unittest.main()
