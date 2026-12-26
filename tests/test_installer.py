import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InstallerTests(unittest.TestCase):
    def test_mouse_acceleration_choice_changes_only_mouse(self):
        for choice, profile in (("default", "flat"), ("no", "adaptive")):
            with self.subTest(choice=choice), tempfile.TemporaryDirectory() as directory:
                staged = Path(directory)
                for source in (ROOT / "configs/niri").glob("*.kdl"):
                    (staged / source.name).write_bytes(source.read_bytes())
                script = (
                    "source modules/lib.sh; source modules/06-desktop-config.sh; "
                    "step_info() { :; }; step_error() { printf '%s\\n' \"$*\" >&2; }; "
                )
                if choice == "no":
                    script += "ask_confirm() { return 1; }; "
                else:
                    script += "OPT_NON_INTERACTIVE=1; "
                script += 'configure_mouse_acceleration "$1"'
                result = subprocess.run(
                    ["bash", "-c", script, "bash", str(staged / "config.kdl")],
                    cwd=ROOT, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                config = (staged / "config.kdl").read_text()
                self.assertIn(f'mouse {{\n        accel-profile "{profile}"\n', config)
                self.assertNotIn('touchpad {\n        accel-profile', config)
                self.assertIn("touchpad {\n        tap\n        natural-scroll\n", config)
                if shutil.which("niri"):
                    validated = subprocess.run(
                        ["niri", "validate", "-c", str(staged / "config.kdl")],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(validated.returncode, 0, validated.stderr)

    def test_piped_bootstrap_reaches_setup_not_terminal_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            fake_bin = home / "bin"
            fake_bin.mkdir()
            git = fake_bin / "git"
            git.write_text(
                '#!/bin/bash\n'
                'if [[ "$1" != clone ]]; then exit 0; fi\n'
                'destination="${@: -1}"\n'
                'mkdir -p "$destination"\n'
                'printf \'echo AUDIT_SETUP_REACHED\\n\' > "$destination/setup.sh"\n'
            )
            git.chmod(0o755)
            read_fd, write_fd = os.pipe()
            os.write(write_fd, (ROOT / "install.sh").read_bytes())
            os.close(write_fd)
            pid, terminal = pty.fork()
            if pid == 0:
                os.chdir(directory)
                os.dup2(read_fd, 0)
                os.close(read_fd)
                os.environ["PATH"] = f"{fake_bin}:/usr/bin:/bin"
                os.environ["HOME"] = directory
                os.environ["TMPDIR"] = directory
                os.execv("/bin/bash", ["bash"])
            os.close(read_fd)
            output = b""
            try:
                os.write(terminal, b"echo AUDIT_TTY_WAS_EXECUTED; exit 0\n")
                while select.select([terminal], [], [], 3)[0]:
                    try:
                        data = os.read(terminal, 65536)
                    except OSError:
                        break
                    if not data:
                        break
                    output += data
            finally:
                finished, _ = os.waitpid(pid, os.WNOHANG)
                if not finished:
                    os.kill(pid, signal.SIGTERM)
                    os.waitpid(pid, 0)
                os.close(terminal)
            self.assertIn(b"AUDIT_SETUP_REACHED", output)
            self.assertNotIn(b"\r\nAUDIT_TTY_WAS_EXECUTED\r\n", output)

    def run_verification(self, successful):
        # All inspected commands are shell functions; no host service/config changes.
        script = """
            source modules/14-verify.sh
            C_CRIMSON= C_BOLD= C_RESET= C_MUTED= C_GREEN= C_YELLOW=
            LOG_FILE=/dev/null
            command() { return STATUS; }
            test() { return STATUS; }
            niri() { return STATUS; }
            run_verify
        """.replace("STATUS", "0" if successful else "1")
        return subprocess.run(
            ["bash", "-c", script], cwd=ROOT,
            capture_output=True, text=True,
        )

    def test_verification_runs_all_checks_without_errexit_abort(self):
        result = self.run_verification(True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("Verification Results:", result.stdout)
        self.assertIn("Installation Completed Successfully", result.stdout)

    def test_failed_verification_runs_to_summary_and_returns_failure(self):
        result = self.run_verification(False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Verification Results:", result.stdout)
        self.assertNotIn("Installation Completed Successfully", result.stdout)

    def test_bootstrap_sparse_pattern_keeps_only_default_wallpaper(self):
        bootstrap = (ROOT / "install.sh").read_text()
        self.assertIn("--sparse", bootstrap)
        self.assertIn('sparse-checkout set --no-cone', bootstrap)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source"
            source.mkdir()
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            (source / "assets/wallpapers").mkdir(parents=True)
            (source / "assets/wallpapers/wallpaperflare.com_wallpaper(22).jpg").write_bytes(b"default")
            (source / "assets/wallpapers/extra.jpg").write_bytes(b"extra")
            (source / "setup.sh").write_text("#!/bin/bash\n")
            subprocess.run(["git", "-C", str(source), "add", "."], check=True)
            subprocess.run(
                ["git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.org",
                 "commit", "-qm", "fixture"], check=True,
            )
            destination = Path(directory) / "destination"
            subprocess.run(
                ["git", "clone", "-q", "--sparse", "--filter=blob:none", "--depth", "1",
                 source.as_uri(), str(destination)],
                check=True, capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(destination), "sparse-checkout", "set", "--no-cone",
                 "/*", "!/assets/wallpapers/*",
                 "/assets/wallpapers/wallpaperflare.com_wallpaper(22).jpg"],
                check=True, capture_output=True,
            )
            self.assertTrue((destination / "setup.sh").exists())
            self.assertTrue((destination / "assets/wallpapers/wallpaperflare.com_wallpaper(22).jpg").exists())
            self.assertFalse((destination / "assets/wallpapers/extra.jpg").exists())
            home = Path(directory) / "home"
            home.mkdir()
            result = subprocess.run(
                ["bash", "-c",
                 "source modules/11-wallpaper.sh; step_info() { :; }; step_error() { :; }; "
                 "ask_confirm() { return 0; }; install_wallpapers \"$FIXTURE_ROOT\""],
                cwd=ROOT,
                env={**os.environ, "HOME": str(home), "FIXTURE_ROOT": str(destination)},
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((destination / "assets/wallpapers/extra.jpg").exists())
            self.assertTrue((home / "Pictures/Wallpapers/extra.jpg").exists())


if __name__ == "__main__":
    unittest.main()
