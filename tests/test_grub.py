import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GrubPublicationTests(unittest.TestCase):
    def run_publication(self, mode):
        # Only temporary user-owned paths; no host sudo or GRUB commands run.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "grub.cfg").write_text("active boot configuration")
            (path / "defaults").write_text("new theme settings")
            (path / "defaults.backup").write_text("original settings")
            script = """
                source modules/09-grub.sh
                sudo() { "$@"; }
                step_error() { echo "$*" >&2; }
                grub-mkconfig() {
                    [[ "$MODE" != generate ]] || return 1
                    if [[ "$MODE" != empty ]]; then echo 'generated configuration' > "$2"; fi
                }
                grub-script-check() { [[ "$MODE" != syntax ]]; }
                mv() {
                    [[ "$MODE" != rename ]] || return 1
                    command mv "$@"
                }
                mktemp() {
                    [[ "$MODE" != temporary ]] || return 1
                    command mktemp "$@"
                }
                generate_and_publish_grub_config "$HOME/grub.cfg" "$HOME/defaults" "$HOME/defaults.backup"
            """
            result = subprocess.run(
                ["bash", "-c", script], cwd=ROOT,
                env={**os.environ, "HOME": directory, "MODE": mode},
                capture_output=True, text=True,
            )
            return (
                result, (path / "grub.cfg").read_text(), (path / "defaults").read_text(),
                list(path.glob("grub.cfg.eva.*")),
            )

    def test_failed_publication_keeps_boot_config_and_restores_defaults(self):
        for mode in ("rename", "empty", "syntax", "temporary", "generate"):
            with self.subTest(failure=mode):
                result, boot_config, defaults, staging = self.run_publication(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(boot_config, "active boot configuration")
                self.assertEqual(defaults, "original settings")
                self.assertEqual(staging, [])

    def test_successful_publication_keeps_new_defaults(self):
        result, boot_config, defaults, staging = self.run_publication("success")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(boot_config, "generated configuration\n")
        self.assertEqual(defaults, "new theme settings")
        self.assertEqual(staging, [])


    def test_configure_grub_menu_defaults_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "grub"
            conf.write_text(
                'GRUB_DEFAULT=0\n'
                '#GRUB_TIMEOUT=10\n'
                'GRUB_DISABLE_OS_PROBER=true\n'
                'GRUB_THEME="/boot/grub/themes/hyperfluent/theme.txt"\n'
            )
            script = """
                source modules/09-grub.sh
                sudo() { "$@"; }
                command() {
                    if [[ "$1" == -v && "$2" == os-prober ]]; then
                        echo /usr/bin/os-prober
                        return 0
                    fi
                    builtin command "$@"
                }
                step_info() { :; }
                configure_grub_menu_defaults "$1"
                configure_grub_menu_defaults "$1"
            """
            result = subprocess.run(
                ["bash", "-c", script, "test", str(conf)], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            text = conf.read_text()
            for line in (
                'GRUB_DISABLE_OS_PROBER=false',
                'GRUB_DISABLE_RECOVERY="true"',
                'GRUB_DISABLE_SUBMENU=y',
                'GRUB_TIMEOUT=5',
            ):
                with self.subTest(line=line):
                    self.assertEqual(text.splitlines().count(line), 1)
            self.assertNotIn('GRUB_TIMEOUT=10', text)
            self.assertIn('GRUB_THEME="/boot/grub/themes/hyperfluent/theme.txt"', text)

    def test_configure_grub_menu_defaults_installs_os_prober_when_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "grub"
            conf.write_text('GRUB_DEFAULT=0\n')
            script = """
                source modules/09-grub.sh
                sudo() { [[ "$1" == pacman ]] && echo "SUDO $*" || "$@"; }
                pacman() { echo "PACMAN $*"; }
                command() {
                    if [[ "$1" == -v && "$2" == os-prober ]]; then return 1; fi
                    builtin command "$@"
                }
                step_info() { :; }
                configure_grub_menu_defaults "$1"
            """
            result = subprocess.run(
                ["bash", "-c", script, "test", str(conf)], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("SUDO pacman -S --needed --noconfirm os-prober", result.stdout)
            self.assertIn('GRUB_DISABLE_OS_PROBER=false', conf.read_text())


if __name__ == "__main__":
    unittest.main()
