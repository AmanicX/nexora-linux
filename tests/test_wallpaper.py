import io
import json
import os
from pathlib import Path
import pwd
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class WallpaperTests(unittest.TestCase):
    def setUp(self):
        self.api = runpy.run_path(str(ROOT / "bin/nexora-wallpaper-sync"))
        self.globals = self.api["sync_all"].__globals__

    def test_settings_fallback_prefers_last_wallpaper(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            default = home / "default.jpg"
            last = home / "last.jpg"
            default.touch()
            last.touch()
            settings = home / "settings.toml"
            settings.write_text(
                "[wallpaper.default]\npath=" + json.dumps(str(default)) +
                "\n[wallpaper.last]\npath=" + json.dumps(str(last)) + "\n"
            )
            self.globals.update(NOCTALIA_SETTINGS=str(settings), DEFAULT_WALLPAPER=str(default))
            with patch("subprocess.run", side_effect=FileNotFoundError):
                self.assertEqual(self.api["get_noctalia_wallpaper"](), str(last))

    def test_malformed_settings_shapes_fall_back_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            default = home / "default.jpg"
            default.touch()
            settings = home / "settings.toml"
            self.globals.update(NOCTALIA_SETTINGS=str(settings), DEFAULT_WALLPAPER=str(default))
            for text in (
                'wallpaper="unexpected"',
                '[wallpaper]\nlast="unexpected"',
                '[wallpaper.last]\npath=["unexpected"]',
                '[wallpaper.last]\npath=123',
                'invalid TOML = {',
            ):
                with self.subTest(text=text):
                    settings.write_text(text)
                    with patch("subprocess.run", side_effect=FileNotFoundError):
                        self.assertEqual(self.api["get_noctalia_wallpaper"](), str(default))

    def test_backend_failures_produce_nonzero_status(self):
        with tempfile.NamedTemporaryFile() as wallpaper:
            self.globals["sync_sddm"] = lambda _: (False, "denied")
            self.globals["sync_grub"] = lambda _: (False, "denied")
            with patch.dict(self.globals, {"sync_avatar": lambda: (None, "not configured")}), \
                 patch("sys.stdout", new=io.StringIO()):
                self.assertEqual(self.api["sync_all"](wallpaper.name), 1)

    def test_optional_absent_backends_are_skipped(self):
        with tempfile.NamedTemporaryFile() as wallpaper, tempfile.TemporaryDirectory() as missing_dir:
            self.globals["sync_sddm"] = lambda _: (None, "not configured")
            self.globals["sync_grub"] = lambda _: (None, "not configured")
            with patch.dict(self.globals, {
                "sync_avatar": lambda: (None, "not configured"),
                "KEYBINDS_DIR": missing_dir,
            }), patch("sys.stdout", new=io.StringIO()):
                self.assertEqual(self.api["sync_all"](wallpaper.name), 0)

    def test_privileged_sync_passes_bytes_not_source_paths(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "source.png"
            Image.new("RGB", (2, 2), "red").save(image)
            self.globals["SDDM_THEME_DIR"] = directory
            (Path(directory) / "configs").mkdir()
            (Path(directory) / "configs/nexora.conf").write_text("[LockScreen]\n")
            with patch("subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
                ok, _ = self.api["sync_sddm"](str(image))
                self.assertTrue(ok)
                args, kwargs = run.call_args
                self.assertEqual(
                    args[0],
                    ["sudo", "-n", "/usr/local/libexec/nexora-wallpaper-install", "sddm"],
                )
                self.assertIsInstance(kwargs["input"], bytes)
                self.assertNotIn(str(image), args[0])

    def test_animated_greeter_retains_video_and_grub_uses_still(self):
        with tempfile.TemporaryDirectory() as directory:
            theme = Path(directory)
            (theme / "configs").mkdir()
            (theme / "backgrounds").mkdir()
            (theme / "configs/nexora.conf").write_text(
                '[LockScreen]\nbackground = "rei.mp4"\n'
                '[LoginScreen]\nbackground = "rei.mp4"\n'
            )
            (theme / "backgrounds/rei.png").write_bytes(b"still")
            grub = theme / "grub"
            grub.mkdir()
            (grub / "theme.txt").touch()
            self.globals.update(SDDM_THEME_DIR=str(theme), GRUB_THEME_DIR=str(grub))
            with patch.dict(self.globals, {"install_image": lambda path, target: (True, path)}):
                self.assertEqual(self.api["sync_sddm"]("desktop"), (None, "Animated greeter background retained"))
                self.assertEqual(self.api["sync_grub"]("desktop"), (True, str(theme / "backgrounds/rei.png")))
                (theme / "backgrounds/rei.png").unlink()
                self.assertEqual(self.api["sync_grub"]("desktop")[0], False)

    def test_rule_does_not_grant_cp_or_all_users(self):
        source = (ROOT / "modules/11-wallpaper.sh").read_text()
        self.assertNotIn("NOPASSWD: /usr/bin/cp", source.split("# Replace the legacy broad cp grant")[0])
        self.assertIn("sudo grep -Fqx", source)
        self.assertNotIn("ALL ALL =", source)
        self.assertIn("visudo", source)
        self.assertIn("/usr/local/libexec/nexora-wallpaper-install avatar", source)

    def test_avatar_path_comes_from_noctalia_shell_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.toml"
            self.globals["NOCTALIA_SETTINGS"] = str(settings)
            settings.write_text('[shell]\navatar_path = "/home/test/picture.png"\n')
            self.assertEqual(self.api["get_noctalia_avatar"](), "/home/test/picture.png")
            settings.write_text('[shell]\navatar_path = ["not a path"]\n')
            self.assertIsNone(self.api["get_noctalia_avatar"]())

    def test_avatar_is_cropped_and_sent_as_png_without_user_path(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            theme = Path(directory)
            (theme / "configs").mkdir()
            (theme / "configs/nexora.conf").touch()
            avatar = theme / "profile.jpg"
            Image.new("RGB", (400, 200), "red").save(avatar)
            self.globals["SDDM_THEME_DIR"] = str(theme)
            with patch("subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
                self.assertTrue(self.api["sync_avatar"](str(avatar))[0])
                args, kwargs = run.call_args
                self.assertEqual(args[0], ["sudo", "-n", "/usr/local/libexec/nexora-wallpaper-install", "avatar"])
                self.assertNotIn(str(avatar), args[0])
                with Image.open(io.BytesIO(kwargs["input"])) as result:
                    self.assertEqual((result.format, result.size), ("PNG", (256, 256)))

    def test_watcher_syncs_avatar_even_without_wallpaper(self):
        self.globals["get_noctalia_wallpaper"] = lambda: None
        self.globals["avatar_signature"] = lambda: ("/home/user/avatar.png", 1, 100)
        with patch.dict(self.globals, {"sync_avatar": lambda path: (True, path)}), \
             patch("time.sleep", side_effect=StopIteration), patch("sys.stdout", new=io.StringIO()) as output:
            with self.assertRaises(StopIteration):
                self.api["watch_mode"]()
        self.assertIn("/home/user/avatar.png", output.getvalue())


class WallpaperInstallerTests(unittest.TestCase):
    def setUp(self):
        self.api = runpy.run_path(str(ROOT / "bin/nexora-wallpaper-install"))

    def test_wallpaper_choice_installs_default_only_or_full_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            (root / "assets/wallpapers").mkdir(parents=True)
            (root / "assets/wallpapers/wallpaperflare.com_wallpaper(22).jpg").write_bytes(b"default")
            (root / "assets/wallpapers/extra.jpg").write_bytes(b"extra")
            for choice in ("n", "y"):
                home = Path(directory) / choice
                home.mkdir()
                script = """
                    set -Eeuo pipefail
                    source modules/11-wallpaper.sh
                    step_info() { :; }
                    step_error() { printf '%s\\n' "$*" >&2; }
                    ask_confirm() { [[ "$CHOICE" == y ]]; }
                    install_wallpapers "$FIXTURE_ROOT"
                """
                result = subprocess.run(
                    ["bash", "-c", script], cwd=ROOT,
                    env={**os.environ, "HOME": str(home), "CHOICE": choice, "FIXTURE_ROOT": str(root)},
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((home / "Pictures/Wallpapers/wallpaperflare.com_wallpaper(22).jpg").exists())
                self.assertEqual((home / "Pictures/Wallpapers/extra.jpg").exists(), choice == "y")

    def test_rejects_paths_and_extra_arguments(self):
        result = subprocess.run(
            ["python3", str(ROOT / "bin/nexora-wallpaper-install"), "/etc/passwd"],
            input=b"not an image",
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)

    def test_rejects_non_image_and_oversized_data(self):
        validate = self.api["validate_payload"]
        with self.assertRaises(ValueError):
            validate("grub", b"shell commands")
        with self.assertRaises(ValueError):
            validate("sddm", b"\xff\xd8\xff" + b"x" * self.api["MAX_BYTES"])

    def test_rejects_wrong_image_format(self):
        with self.assertRaises(ValueError):
            self.api["validate_payload"]("grub", b"\xff\xd8\xffJPEG")
        with self.assertRaises(ValueError):
            self.api["validate_payload"]("avatar", b"\xff\xd8\xffJPEG")

    def test_avatar_filename_is_from_sudo_uid_not_user_input(self):
        username = pwd.getpwuid(os.getuid()).pw_name
        with patch.dict(os.environ, {"SUDO_UID": str(os.getuid()), "SUDO_USER": "somebodyelse"}):
            self.assertEqual(self.api["avatar_filename"](), f"{username}.face.icon")
        with patch.dict(os.environ, {"SUDO_UID": "0"}):
            with self.assertRaises(ValueError):
                self.api["avatar_filename"]()
        with patch.dict(os.environ, {"SUDO_UID": "not-an-id"}):
            with self.assertRaises(ValueError):
                self.api["avatar_filename"]()

    def test_atomic_write_does_not_follow_destination_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            victim = path / "victim"
            victim.write_bytes(b"original")
            (path / "background.png").symlink_to(victim)
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with self.assertRaises((OSError, ValueError)):
                    self.api["atomic_install"](fd, "background.png", b"image")
            finally:
                os.close(fd)
            self.assertEqual(victim.read_bytes(), b"original")

    def test_atomic_write_uses_public_readable_nonexecutable_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                self.api["atomic_install"](fd, "background.png", b"image")
            finally:
                os.close(fd)
            target = Path(directory) / "background.png"
            self.assertEqual(target.read_bytes(), b"image")
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)
            self.assertEqual(len(list(Path(directory).iterdir())), 1)

    def test_avatar_install_cannot_replace_other_account_or_follow_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            faces = Path(directory)
            (faces / "other.face.icon").write_bytes(b"keep")
            (faces / "mine.face.icon").symlink_to("other.face.icon")
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with self.assertRaises(ValueError):
                    self.api["atomic_install"](fd, "other.face.icon", b"image", {"mine.face.icon"})
                with self.assertRaises(ValueError):
                    self.api["atomic_install"](fd, "mine.face.icon", b"image", {"mine.face.icon"})
                (faces / "mine.face.icon").unlink()
                self.api["atomic_install"](fd, "mine.face.icon", b"image", {"mine.face.icon"})
            finally:
                os.close(fd)
            self.assertEqual((faces / "other.face.icon").read_bytes(), b"keep")
            self.assertEqual((faces / "mine.face.icon").read_bytes(), b"image")

    def test_greeter_theme_validates_palette_and_preserves_layout_without_touching_animated(self):
        import json

        valid = {
            "primary": "#D95757", "on_primary": "#0B0E14", "secondary": "#E6B450",
            "error": "#AAD94C", "surface": "#0B0E14", "on_surface": "#D1D1C7",
            "surface_container": "#1E222A", "on_surface_variant": "#8E959E",
            "outline_variant": "#565B66",
        }
        parsed = self.api["validate_payload"]("greeter-theme", json.dumps(valid).encode())
        self.assertEqual(parsed, valid)

        bad = dict(valid, primary="not-a-color")
        with self.assertRaises(ValueError):
            self.api["validate_payload"]("greeter-theme", json.dumps(bad).encode())
        with self.assertRaises(ValueError):
            self.api["validate_payload"]("greeter-theme", b"not json")

        self.assertIsNone(self.api["detect_default_template"](
            '[LockScreen]\nbackground = "silvia.mp4"\n[LoginScreen]\nbackground = "silvia.mp4"\n'
        ))
        self.assertEqual(
            self.api["detect_default_template"]('[LoginScreen.LoginArea]\nposition = "left"\n'),
            "default-left.conf",
        )
        self.assertEqual(
            self.api["detect_default_template"]('[LoginScreen.LoginArea]\nposition = "right"\n'),
            "default-right.conf",
        )
        default_conf = (ROOT / "themes/sddm/silent/configs/default.conf").read_text()
        rendered = self.api["apply_palette_to_config"](default_conf, valid)
        self.assertEqual(rendered.count('background = "nexora-wallpaper.jpg"'), 2)
        self.assertIn('color = "#D95757"', rendered)
        self.assertIn('background-color = "#1E222A"', rendered)
        self.assertIn('active-content-color = "#0B0E14"', rendered)

    def test_rejects_user_writable_directory_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises((OSError, ValueError)):
                self.api["open_trusted_directory"](directory)


if __name__ == "__main__":
    unittest.main()
