import os
import hashlib
import fcntl
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REAL_RUN = subprocess.run


class KeybindTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        for source in (ROOT / "configs/niri").glob("*.kdl"):
            shutil.copy2(source, self.path / source.name)
        self.api = runpy.run_path(str(ROOT / "bin/nexora-keybinds-manager"))
        self.globals = self.api["apply_edit"].__globals__
        self.globals.update(
            CONFIG=str(self.path / "keybinds.kdl"),
            NIRI_CONFIG=str(self.path / "config.kdl"),
            OUT=str(self.path / "keybinds.json"),
            REPO_CONFIG=str(self.path / "must-not-be-written.kdl"),
        )
        (self.path / "must-not-be-written.kdl").write_text("untouched")
        self.binds = self.api["parse_file"](self.globals["CONFIG"])
        self.terminal = next(b for b in self.binds if b["key_spec"] == "Mod+Return")
        self.files = next(b for b in self.binds if b["key_spec"] == "Mod+E")

    def safe_run(self, command, **kwargs):
        if command[:2] == ["niri", "validate"]:
            return REAL_RUN(command, **kwargs)
        if command[:2] == ["niri", "msg"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        raise AssertionError(f"Unexpected external command: {command}")

    def test_replace_disables_only_the_conflicting_binding(self):
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+E")
        self.assertTrue(ok, message)
        binds = self.api["parse_file"](self.globals["CONFIG"])
        self.assertEqual(sum(b["norm_spec"] == "Mod+E" for b in binds), 1)
        self.assertEqual(len(binds), len(self.binds) - 1)
        self.assertIn('spawn "kitty"', next(b["action"] for b in binds if b["norm_spec"] == "Mod+E"))
        self.assertEqual((self.path / "must-not-be-written.kdl").read_text(), "untouched")

    def test_swap_preserves_both_actions(self):
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](
                self.terminal["line_no"], "Mod+E", mode="swap",
                swap_line_no=self.files["line_no"],
            )
        self.assertTrue(ok, message)
        binds = self.api["parse_file"](self.globals["CONFIG"])
        self.assertEqual(len(binds), len(self.binds))
        self.assertIn('spawn "luciole"', next(b["action"] for b in binds if b["norm_spec"] == "Mod+Return"))

    def test_rejected_edit_leaves_live_file_unchanged(self):
        original = Path(self.globals["CONFIG"]).read_bytes()
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, _ = self.api["apply_edit"](self.terminal["line_no"], "Mod+NotARealKeysym123")
        self.assertFalse(ok)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), original)

    def test_cache_write_failure_rolls_back_live_file(self):
        original = Path(self.globals["CONFIG"]).read_bytes()
        self.globals["generate_json"] = lambda: (_ for _ in ()).throw(OSError("disk full"))
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertFalse(ok, message)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), original)

    def test_backup_symlink_cannot_overwrite_an_unrelated_file(self):
        victim = self.path / "unrelated"
        victim.write_text("keep me")
        backup = Path(self.globals["CONFIG"] + ".bak")
        backup.symlink_to(victim)
        original = Path(self.globals["CONFIG"]).read_bytes()
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertTrue(ok, message)
        self.assertEqual(victim.read_text(), "keep me")
        self.assertFalse(backup.is_symlink())
        self.assertEqual(backup.read_bytes(), original)

    def test_main_config_changed_during_validation_refuses_the_edit(self):
        original = Path(self.globals["CONFIG"]).read_bytes()
        main = Path(self.globals["NIRI_CONFIG"])

        def validate_then_change_main(command, **kwargs):
            result = self.safe_run(command, **kwargs)
            if command[:2] == ["niri", "validate"]:
                main.write_text(main.read_text() + "\n// external edit\n")
            return result

        with patch("subprocess.run", side_effect=validate_then_change_main):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertFalse(ok)
        self.assertIn("changed", message)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), original)

    def test_concurrent_keybind_edit_is_refused(self):
        original = Path(self.globals["CONFIG"]).read_bytes()
        with (self.path / ".nexora-keybinds.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch("subprocess.run", side_effect=self.safe_run):
                ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertFalse(ok)
        self.assertIn("already running", message)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), original)

    def test_validation_timeout_preserves_config_and_cleans_staging(self):
        original = Path(self.globals["CONFIG"]).read_bytes()
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("niri", 15)):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertFalse(ok)
        self.assertIn("timed out", message)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), original)
        self.assertEqual(list(self.path.glob(".nexora-*.kdl")), [])

    def test_second_staging_file_failure_cleans_the_first_file(self):
        original = Path(self.globals["CONFIG"]).read_bytes()
        real_mkstemp = tempfile.mkstemp
        calls = 0

        def fail_second_file(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("disk full")
            return real_mkstemp(**kwargs)

        with patch("tempfile.mkstemp", side_effect=fail_second_file):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertFalse(ok, message)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), original)
        self.assertEqual(list(self.path.glob(".nexora-*.kdl")), [])

    def test_reload_timeout_reports_the_validated_edit_as_saved(self):
        def run(command, **kwargs):
            self.assertIsNotNone(kwargs.get("timeout"), "Niri calls must be bounded")
            if command[:2] == ["niri", "msg"]:
                raise subprocess.TimeoutExpired(command, 5)
            return self.safe_run(command, **kwargs)

        with patch("subprocess.run", side_effect=run):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertTrue(ok, message)
        self.assertIn("saved", message.lower())
        terminal = next(b for b in self.api["parse_file"](self.globals["CONFIG"]) if '"kitty"' in b["action"])
        self.assertEqual(terminal["norm_spec"], "Mod+Alt+T")

    def test_cache_failure_does_not_erase_a_concurrent_external_edit(self):
        config = Path(self.globals["CONFIG"])

        def fail_after_external_edit():
            config.write_text("external edit must survive\n")
            raise OSError("cache write failed")

        self.globals["generate_json"] = fail_after_external_edit
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](self.terminal["line_no"], "Mod+Alt+T")
        self.assertFalse(ok, message)
        self.assertEqual(config.read_text(), "external edit must survive\n")
        self.assertIn("changed", message)

    def test_stale_swap_line_is_refused(self):
        original = Path(self.globals["CONFIG"]).read_bytes()
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, _ = self.api["apply_edit"](
                self.terminal["line_no"], "Mod+E", mode="swap", swap_line_no=1,
            )
        self.assertFalse(ok)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), original)

    def test_comments_and_quoted_braces_do_not_hide_bindings(self):
        config = Path(self.globals["CONFIG"])
        config.write_text(
            'binds {\n // } harmless comment\n /* { nested /* } */ comment */\n'
            ' Mod+A { spawn "echo" "}"; }\n'
            ' /- Mod+X { spawn "kitty"; }\n'
            ' Mod+B { spawn "nautilus"; }\n}\n'
        )
        self.assertEqual(
            [b["key_spec"] for b in self.api["parse_file"](config)], ["Mod+A", "Mod+B"],
        )

    def test_multiline_binding_can_be_edited_and_replaced_without_losing_actions(self):
        config = Path(self.globals["CONFIG"])
        config.write_text(
            'binds {\n Mod+A {\n   spawn "kitty";\n }\n'
            ' Mod+B {\n   spawn "nautilus";\n }\n}\n'
        )
        binds = self.api["parse_file"](config)
        self.assertEqual(len(binds), 2)
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](binds[0]["line_no"], "Mod+B")
        self.assertTrue(ok, message)
        remaining = self.api["parse_file"](config)
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["norm_spec"], "Mod+B")
        self.assertIn('"kitty"', remaining[0]["action"])
        self.assertIn('"nautilus"', config.read_text())

    def test_raw_strings_do_not_change_parser_depth(self):
        config = Path(self.globals["CONFIG"])
        config.write_text('binds {\n Mod+A { spawn "echo" r#"}"#; }\n Mod+B { quit; }\n}\n')
        self.assertEqual(len(self.api["parse_file"](config)), 2)

    def test_stale_overlay_revision_cannot_edit_a_different_binding(self):
        config = Path(self.globals["CONFIG"])
        revision = hashlib.sha256(config.read_bytes()).hexdigest()
        config.write_text("// externally edited\n" + config.read_text())
        before = config.read_bytes()
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](
                self.terminal["line_no"], "Mod+Alt+T", expected_revision=revision,
            )
        self.assertFalse(ok)
        self.assertIn("changed", message)
        self.assertEqual(config.read_bytes(), before)

    def test_crlf_config_can_be_edited_without_false_stale_detection(self):
        config = Path(self.globals["CONFIG"])
        config.write_bytes(config.read_bytes().replace(b"\n", b"\r\n"))
        revision = hashlib.sha256(config.read_bytes()).hexdigest()
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, message = self.api["apply_edit"](
                self.terminal["line_no"], "Mod+Alt+T", expected_revision=revision,
            )
        self.assertTrue(ok, message)
        self.assertIn(b"\r\n", config.read_bytes())
        binds = self.api["parse_file"](config)
        terminal = next(b for b in binds if '"kitty"' in b["action"])
        self.assertEqual(terminal["norm_spec"], "Mod+Alt+T")

    def test_commented_include_cannot_bypass_staged_validation(self):
        main = Path(self.globals["NIRI_CONFIG"])
        main.write_text(main.read_text().replace(
            'include "keybinds.kdl"',
            '/*\ninclude "keybinds.kdl"\n*/\ninclude "other.kdl"',
        ))
        shutil.copy2(self.globals["CONFIG"], self.path / "other.kdl")
        before = Path(self.globals["CONFIG"]).read_bytes()
        with patch("subprocess.run", side_effect=self.safe_run):
            ok, _ = self.api["apply_edit"](self.terminal["line_no"], "Mod+NotARealKeysym123")
        self.assertFalse(ok)
        self.assertEqual(Path(self.globals["CONFIG"]).read_bytes(), before)

    def test_invalid_staged_config_does_not_replace_the_live_config(self):
        home = self.path / "home"
        live = home / ".config/niri"
        live.mkdir(parents=True)
        (live / "config.kdl").write_text("valuable live configuration")
        script = """
            source modules/06-desktop-config.sh
            step_header() { :; }
            step_info() { :; }
            step_success() { :; }
            step_error() { :; }
            niri() { return 1; }
            run_desktop_config
        """
        result = subprocess.run(
            ["bash", "-c", script], cwd=ROOT, env={**os.environ, "HOME": str(home)},
            capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((live / "config.kdl").read_text(), "valuable live configuration")

    def test_defaults_have_no_personal_paths_or_monitor_ids(self):
        text = (ROOT / "configs/noctalia/settings.toml").read_text()
        self.assertNotIn("/home/apex", text)
        self.assertNotIn("eDP-1", text)
        self.assertIn("wallpaperflare.com_wallpaper(22).jpg", text)
        settings = tomllib.loads(text)
        companion = tomllib.loads((ROOT / "configs/noctalia/noctalia-integration.toml").read_text())
        self.assertEqual(settings["theme"]["source"], companion["theme"]["source"])
        self.assertEqual(settings["theme"]["wallpaper_scheme"], companion["theme"]["wallpaper_scheme"])
        manager = (ROOT / "bin/nexora-keybinds-manager").read_text()
        self.assertNotIn("/run/media/apex", manager)

    def test_noctalia_deployment_expands_the_installing_users_home(self):
        home = self.path / "home with spaces"
        home.mkdir()
        script = """
            source modules/06-desktop-config.sh
            step_header() { :; }
            step_info() { :; }
            step_success() { :; }
            step_error() { echo "$*" >&2; }
            ask_confirm() { return 0; }
            xdg-user-dirs-update() { :; }
            run_desktop_config
        """
        result = subprocess.run(
            ["bash", "-c", script], cwd=ROOT,
            env={**os.environ, "HOME": str(home)}, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        settings = tomllib.loads((home / ".local/state/noctalia/settings.toml").read_text())
        self.assertEqual(
            settings["wallpaper"]["default"]["path"],
            str(home / "Pictures/Wallpapers/wallpaperflare.com_wallpaper(22).jpg"),
        )

    def test_keybinds_theme_sync_resolves_community_builtin_and_light_palettes(self):
        sync_api = runpy.run_path(str(ROOT / "configs/quickshell/keybinds/theme_sync.py"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = root / "settings.toml"
            community_dir = root / "community-palettes"
            community_dir.mkdir()
            (community_dir / "GitHub%20Dark.json").write_text(
                '{"version":2,"dark":{"primary":"#58a6ff","on_primary":"#010409","secondary":"#bc8cff",'
                '"error":"#f85149","surface":"#010409","on_surface":"#c9d1d9","surface_container":"#161b22",'
                '"on_surface_variant":"#8b949e","outline_variant":"#30363d","hover":"#21262d",'
                '"terminal":{"normal":{"green":"#3fb950","yellow":"#d29922"}}},'
                '"light":{"primary":"#0969da","on_primary":"#ffffff","secondary":"#1a7f37",'
                '"error":"#cf222e","surface":"#ffffff","on_surface":"#1f2328","surface_container":"#f6f8fa",'
                '"on_surface_variant":"#656d76","outline_variant":"#d0d7de"}}',
                encoding="utf-8",
            )
            out = root / "theme.json"

            # 1. Community dark palette
            settings.write_text('[theme]\nsource = "community"\ncommunity_palette = "GitHub Dark"\nmode = "dark"\n')
            palette = sync_api["write_theme_json"](
                output_path=out, settings_path=settings, community_dir=community_dir
            )
            self.assertEqual(palette["primary"], "#58a6ff")
            self.assertEqual(palette["surface"], "#010409")
            self.assertEqual(palette["success"], "#3fb950")
            self.assertEqual(palette["mode"], "dark")
            self.assertEqual(palette["theme_name"], "GitHub Dark")
            self.assertTrue(out.is_file())

            # 2. Community light palette
            settings.write_text('[theme]\nsource = "community"\ncommunity_palette = "GitHub Dark"\nmode = "light"\n')
            light = sync_api["write_theme_json"](
                output_path=out, settings_path=settings, community_dir=community_dir
            )
            self.assertEqual(light["mode"], "light")
            self.assertEqual(light["primary"], "#0969da")
            self.assertEqual(light["surface"], "#ffffff")

            # 3. Builtin palette fallback
            settings.write_text('[theme]\nsource = "builtin"\nbuiltin = "Catppuccin"\nmode = "dark"\n')
            cat = sync_api["write_theme_json"](
                output_path=out, settings_path=settings, community_dir=community_dir
            )
            self.assertEqual(cat["primary"], "#cba6f7")
            self.assertEqual(cat["theme_name"], "Catppuccin")


if __name__ == "__main__":
    unittest.main()
