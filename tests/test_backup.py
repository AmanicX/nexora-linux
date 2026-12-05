import os
import fcntl
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BackupTests(unittest.TestCase):
    def test_old_eva_backup_is_listed_without_moving_it(self):
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory) / "eva_backups/backup_fixture"
            backup.mkdir(parents=True)
            result = subprocess.run(
                ["bash", str(ROOT / "bin/nexora-restore")],
                input="1\nn\n", env={**os.environ, "HOME": directory},
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(str(backup), result.stdout)
            self.assertTrue(backup.is_dir())

    def test_concurrent_restore_is_refused_before_changing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            backup = home / "nexora_backups/backup_fixture/config/niri"
            backup.mkdir(parents=True)
            (backup / "config.kdl").write_text("saved")
            lock = home / ".local/state/nexora/restore.lock"
            lock.parent.mkdir(parents=True)
            with lock.open("w") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = subprocess.run(
                    ["bash", str(ROOT / "bin/nexora-restore"), str(backup.parent.parent)],
                    input="y\n", env={**os.environ, "HOME": directory}, capture_output=True, text=True,
                )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already running", result.stderr)
            self.assertFalse((home / ".config/niri").exists())

    def test_compatibility_link_preserves_an_existing_unrelated_helper(self):
        with tempfile.TemporaryDirectory() as directory:
            link = Path(directory) / "astra-keybinds-start"
            link.write_text("unrelated helper")
            script = """
                source modules/07-keybind-popup.sh
                sudo() { "$@"; }
                step_warn() { :; }
                install_compat_link /usr/local/bin/nexora-keybinds-start "$1"
            """
            result = subprocess.run(
                ["bash", "-c", script, "test", str(link)], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(link.read_text(), "unrelated helper")
            self.assertFalse(link.is_symlink())

    def test_copy_failure_preserves_all_live_configurations(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            backup = home / "nexora_backups/backup_fixture"
            for name in ("kitty", "niri"):
                (backup / "config" / name).mkdir(parents=True)
                (backup / "config" / name / "saved").write_text("backup")
                live = home / ".config" / name
                live.mkdir(parents=True)
                (live / "current").write_text("keep me")
            fake = home / "fake"
            fake.mkdir()
            cp = fake / "cp"
            cp.write_text('#!/bin/bash\n[[ "$*" != *"/kitty"* ]] || exit 1\nexec /usr/bin/cp "$@"\n')
            cp.chmod(0o755)
            result = subprocess.run(
                ["bash", str(ROOT / "bin/nexora-restore"), str(backup)], input="y\n",
                env={**os.environ, "HOME": directory, "PATH": f"{fake}:/usr/bin:/bin"},
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            for name in ("kitty", "niri"):
                self.assertEqual((home / ".config" / name / "current").read_text(), "keep me")

    def test_rename_failure_rolls_back_previously_restored_components(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            backup = home / "nexora_backups/backup_fixture"
            for name in ("kitty", "niri"):
                (backup / "config" / name).mkdir(parents=True)
                (backup / "config" / name / "saved").write_text("backup")
                live = home / ".config" / name
                live.mkdir(parents=True)
                (live / "current").write_text("keep me")
            fake = home / "fake"
            fake.mkdir()
            mv = fake / "mv"
            mv.write_text(
                '#!/bin/bash\n'
                '[[ "$*" != *"/new "*"${HOME}/.config/kitty" ]] || exit 1\n'
                'exec /usr/bin/mv "$@"\n'
            )
            mv.chmod(0o755)
            result = subprocess.run(
                ["bash", str(ROOT / "bin/nexora-restore"), str(backup)], input="y\n",
                env={**os.environ, "HOME": directory, "PATH": f"{fake}:/usr/bin:/bin"},
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            for name in ("kitty", "niri"):
                self.assertEqual((home / ".config" / name / "current").read_text(), "keep me")

    def test_successful_restore_keeps_previous_configuration_for_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            backup = home / "nexora_backups/backup_fixture"
            (backup / "config/niri").mkdir(parents=True)
            (backup / "config/niri/config.kdl").write_text("saved")
            live = home / ".config/niri"
            live.mkdir(parents=True)
            (live / "config.kdl").write_text("current")
            result = subprocess.run(
                ["bash", str(ROOT / "bin/nexora-restore"), str(backup)], input="y\n",
                env={**os.environ, "HOME": directory}, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((live / "config.kdl").read_text(), "saved")
            previous = list((home / ".config").glob(".nexora-restore.*/previous/config.kdl"))
            self.assertEqual(len(previous), 1)
            self.assertEqual(previous[0].read_text(), "current")

    def test_symlinked_config_and_nested_files_are_independent_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            original = home / "dotfiles/niri"
            original.mkdir(parents=True)
            config = original / "config.kdl"
            config.write_text("original")
            external = home / "external.kdl"
            external.write_text("included")
            (original / "included.kdl").symlink_to(external)
            (home / ".config").mkdir()
            (home / ".config/niri").symlink_to(original, target_is_directory=True)
            script = """
                source modules/01-backup.sh
                step_header() { :; }
                step_info() { :; }
                step_success() { :; }
                ask_confirm() { return 0; }
                run_backup
            """
            result = subprocess.run(
                ["bash", "-c", script], cwd=ROOT,
                env={**os.environ, "HOME": directory}, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            backup = next((home / "nexora_backups").glob("backup_*"))
            config.write_text("overwritten")
            external.write_text("overwritten")
            self.assertFalse((backup / "config/niri").is_symlink())
            self.assertEqual((backup / "config/niri/config.kdl").read_text(), "original")
            self.assertEqual((backup / "config/niri/included.kdl").read_text(), "included")

    def test_prompt_theme_is_backed_up_and_restorable(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            prompt = home / ".config/ohmyposh"
            prompt.mkdir(parents=True)
            (prompt / "1_shell.omp.json").write_text('{"original": true}')
            script = """
                source modules/01-backup.sh
                step_header() { :; }
                step_info() { :; }
                step_success() { :; }
                ask_confirm() { return 0; }
                run_backup
            """
            result = subprocess.run(
                ["bash", "-c", script], cwd=ROOT,
                env={**os.environ, "HOME": directory}, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            backup = next((home / "nexora_backups").glob("backup_*"))
            self.assertEqual((backup / "config/ohmyposh/1_shell.omp.json").read_text(), '{"original": true}')
            (prompt / "1_shell.omp.json").write_text('{"original": false}')
            result = subprocess.run(
                ["bash", str(ROOT / "bin/nexora-restore"), str(backup)], input="y\n",
                env={**os.environ, "HOME": directory}, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((prompt / "1_shell.omp.json").read_text(), '{"original": true}')

    def test_restore_works_without_existing_config_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            backup = home / "nexora_backups/backup_fixture"
            (backup / "config/niri").mkdir(parents=True)
            (backup / "config/niri/config.kdl").write_text("saved")
            result = subprocess.run(
                ["bash", str(ROOT / "bin/nexora-restore"), str(backup)], input="y\n",
                env={**os.environ, "HOME": directory}, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((home / ".config/niri/config.kdl").read_text(), "saved")

    def test_restore_and_browser_helpers_are_installed(self):
        deployment = (ROOT / "modules/07-keybind-popup.sh").read_text()
        self.assertIn('${script_root}/bin/nexora-restore', deployment)
        self.assertIn('${script_root}/bin/nexora-default-browser', deployment)
        bindings = (ROOT / "configs/niri/keybinds.kdl").read_text()
        self.assertIn('spawn "nexora-default-browser"', bindings)


if __name__ == "__main__":
    unittest.main()
