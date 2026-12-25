import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LOGGING = """
step_header() { :; }
step_info() { :; }
step_success() { :; }
step_warn() { :; }
step_error() { echo "$*" >&2; }
"""


class PackageTests(unittest.TestCase):
    def test_winexe_runners_supports_install_now_and_install_later(self):
        base = """
            source modules/05-desktop-packages.sh
            AUR_HELPER=aur_helper
            pacman() { [[ "$1" == -Si ]]; }
            sudo() { echo "PACMAN $*"; }
            aur_helper() { echo "AUR $*"; }
            python3() { echo "PYTHON $*"; }
            command() {
                if [[ "$1" == -v && "$2" == umu-run ]]; then
                    echo /usr/bin/umu-run
                    return 0
                fi
                builtin command "$@"
            }
        """ + LOGGING
        later = subprocess.run(
            ["bash", "-c", base + "\nOPT_WINDOWS_RUNNERS=later install_optional_winexe_runners\n"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertNotIn("PACMAN ", later.stdout)
        self.assertNotIn("PYTHON ", later.stdout)

        now = subprocess.run(
            ["bash", "-c", base + "\nOPT_WINDOWS_RUNNERS=now install_optional_winexe_runners\n"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(now.returncode, 0, now.stderr)
        self.assertIn("PACMAN pacman -S --needed --noconfirm wine umu-launcher", now.stdout)
        self.assertIn("--setup-proton", now.stdout)

    def test_spotify_is_opt_in_and_uses_aur_if_not_in_repos(self):
        base = """
            source modules/05-desktop-packages.sh
            AUR_HELPER=aur_helper
            pacman() { return 1; }
            aur_helper() { echo "AUR $*"; }
            sudo() { echo "PACMAN $*"; }
        """ + LOGGING
        declined = subprocess.run(
            ["bash", "-c", base + '\nask_confirm() { [[ "$2" == y ]]; }\ninstall_optional_spotify\n'],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(declined.returncode, 0, declined.stderr)
        self.assertNotIn("AUR ", declined.stdout)
        accepted = subprocess.run(
            ["bash", "-c", base + "\nask_confirm() { return 0; }\ninstall_optional_spotify\n"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertIn("AUR -S --needed --noconfirm spotify", accepted.stdout)

    def test_nvidia_install_passes_headers_and_checks_module_builds(self):
        script = """
            source modules/05-desktop-packages.sh
            OPT_GPU_VENDOR=nvidia AUR_HELPER=unused
            ask_confirm() { [[ "$1" == *"GTX 10 series"* ]] && return 1; return 0; }
            pacman() { return 0; }
            sudo() { echo "INSTALL $*"; }
            nvidia_kernel_headers() { echo linux-fixture-headers; }
            verify_nvidia_modules() { echo MODULE_BUILD_CHECKED; }
            install_nexora_shell() { echo NEXORA_SHELL_INSTALLED; }
            install_optional_winexe_runners() { :; }
        """ + LOGGING + "\nrun_desktop_packages\n"
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("linux-fixture-headers", result.stdout)
        self.assertIn("MODULE_BUILD_CHECKED", result.stdout)

    def test_declined_nvidia_install_does_not_use_inherited_driver_flag(self):
        script = """
            source modules/05-desktop-packages.sh
            OPT_GPU_VENDOR=nvidia AUR_HELPER=unused INSTALL_NVIDIA_DKMS=1
            ask_confirm() { return 1; }
            pacman() { return 0; }
            sudo() { echo "INSTALL $*"; }
            verify_nvidia_modules() { echo UNEXPECTED_DRIVER_CHECK; return 1; }
            install_nexora_shell() { :; }
            install_optional_winexe_runners() { :; }
        """ + LOGGING + "\nrun_desktop_packages\n"
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("UNEXPECTED_DRIVER_CHECK", result.stdout)
        self.assertNotIn("nvidia-dkms", result.stdout)

    def test_legacy_nvidia_580xx_driver_uses_aur_helper(self):
        script = """
            source modules/05-desktop-packages.sh
            OPT_GPU_VENDOR=nvidia AUR_HELPER=aur_helper
            ask_confirm() { [[ "$1" == *"GTX 10 series"* ]]; }
            pacman() { [[ "$1" != -Si || "$2" != lib32-nvidia-utils ]]; }
            sudo() { echo "INSTALL $*"; }
            aur_helper() { echo "AUR $*"; }
            command() {
                if [[ "$1" == -v && "$2" == aur_helper ]]; then
                    echo /usr/bin/aur_helper
                    return 0
                fi
                builtin command "$@"
            }
            nvidia_kernel_headers() { echo linux-headers; }
            verify_nvidia_modules() { echo MODULE_BUILD_CHECKED; }
            install_nexora_shell() { :; }
            install_optional_winexe_runners() { :; }
        """ + LOGGING + "\nrun_desktop_packages\n"
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("AUR -S --needed --noconfirm nvidia-580xx-dkms nvidia-580xx-utils", result.stdout)
        pacman_line = next(
            line for line in result.stdout.splitlines()
            if line.startswith("INSTALL pacman -S --needed")
        )
        self.assertNotIn("nvidia-dkms", pacman_line)
        self.assertIn("linux-headers", pacman_line)
        self.assertIn("MODULE_BUILD_CHECKED", result.stdout)

    def test_gpu_vendor_is_selected_interactively(self):
        for choice, expected in (("1", "intel"), ("2", "amd"), ("3", "nvidia"), ("", "none")):
            with self.subTest(choice=choice):
                script = """
                    source modules/05-desktop-packages.sh
                    read_gpu_choice() { printf '%s\\n' "$CHOICE_VALUE"; }
                """ + LOGGING + f'\nCHOICE_VALUE="{choice}"; select_gpu_vendor; echo "$SELECTED_GPU_VENDOR"\n'
                result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(result.stdout.strip().splitlines()[-1].endswith(expected))
                self.assertIn("Select your GPU vendor", result.stdout)

    def test_non_interactive_install_skips_vendor_drivers_by_default(self):
        script = "source modules/05-desktop-packages.sh\nOPT_NON_INTERACTIVE=1\nselect_gpu_vendor\necho \"$SELECTED_GPU_VENDOR\"\n"
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "none")

    def test_amd_and_intel_vendor_packages_follow_user_selection(self):
        for vendor, package in (("amd", "vulkan-radeon"), ("intel", "vulkan-intel")):
            with self.subTest(vendor=vendor):
                script = f"""
                    source modules/05-desktop-packages.sh
                    OPT_GPU_VENDOR={vendor} AUR_HELPER=aur_helper
                    pacman() {{ return 1; }}
                    sudo() {{ echo "INSTALL $*"; }}
                    aur_helper() {{ echo "AUR $*"; }}
                    install_nexora_shell() {{ :; }}
                    install_optional_winexe_runners() {{ :; }}
                """ + LOGGING + "\nrun_desktop_packages\n"
                result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(package, result.stdout)

    def test_aur_helper_prefers_paru_over_yay(self):
        script = """
            source modules/03-aur-helper.sh
            is_helper_functional() { [[ "$1" == paru || "$1" == yay ]]; }
            paru() { echo "paru 2.1.0"; }
        """ + LOGGING + '\nrun_aur_helper\necho "HELPER=$AUR_HELPER"\n'
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("HELPER=paru", result.stdout)

    def test_runtime_dependencies_are_explicit(self):
        packages = (ROOT / "modules/05-desktop-packages.sh").read_text()
        for name in ("xdg-utils", "xdg-user-dirs", "upower"):
            with self.subTest(package=name):
                self.assertIn(name, packages)

    def test_luciole_installs_from_aur_when_not_in_official_repos(self):
        script = """
            source modules/05-desktop-packages.sh
            OPT_GPU_VENDOR=none AUR_HELPER=aur_helper
            pacman() { [[ "$1" != -Si || "$2" != luciole ]]; }
            sudo() { echo "PACMAN $*"; }
            aur_helper() { echo "AUR $*"; }
            install_nexora_shell() { :; }
            install_optional_winexe_runners() { :; }
        """ + LOGGING + "\nrun_desktop_packages\n"
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("luciole-git", result.stdout)
        self.assertNotIn(" nautilus", result.stdout)

    def test_file_manager_binding_opens_luciole(self):
        binding = (ROOT / "configs/niri/keybinds.kdl").read_text()
        self.assertIn('Mod+E repeat=false hotkey-overlay-title="Open files (Luciole)" { spawn "luciole"; }', binding)
        popup = (ROOT / "configs/quickshell/keybinds/keybinds.json").read_text()
        self.assertIn('"action": "spawn \\"luciole\\""', popup)

    def test_nexora_shell_builds_and_installs_from_fork(self):
        with tempfile.TemporaryDirectory() as directory:
            src_dir = Path(directory) / "nexora-shell"
            script = """
                source modules/05-desktop-packages.sh
                NEXORA_SHELL_SRC_DIR="$1"
                pacman() { [[ "$1" == -Q && "$2" == noctalia ]]; }
                sudo() { echo "SUDO $*"; }
                git() { echo "GIT $*"; }
                meson() { echo "MESON $*"; }
            """ + LOGGING + "\ninstall_nexora_shell\n"
            result = subprocess.run(
                ["bash", "-c", script, "test", str(src_dir)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("GIT clone --depth 1 --branch v0.2.1 https://github.com/AmanicX/nexora-shell.git", result.stdout)
            self.assertIn("MESON compile -C", result.stdout)
            self.assertIn("SUDO meson install -C", result.stdout)
            self.assertIn("SUDO ln -sfn /usr/local/bin/noctalia /usr/local/bin/nexora-shell", result.stdout)
            self.assertIn("SUDO pacman -R --noconfirm noctalia", result.stdout)

    def test_configure_pacman_options_adds_ilovecandy_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            conf = Path(directory) / "pacman.conf"
            conf.write_text("[options]\nHoldPkg = pacman glibc\n#Color\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n")
            script = """
                source modules/02-system-update.sh
                sudo() { "$@"; }
            """ + LOGGING + '\nconfigure_pacman_options "$1"\nconfigure_pacman_options "$1"\n'
            result = subprocess.run(
                ["bash", "-c", script, "test", str(conf)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            text = conf.read_text()
            self.assertIn("\nColor\n", text)
            self.assertEqual(text.splitlines().count("ILoveCandy"), 1)
            self.assertLess(text.index("[options]"), text.index("ILoveCandy"))
            self.assertLess(text.index("ILoveCandy"), text.index("[core]"))

    def test_installed_nvidia_modules_pass_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            kernel = Path(directory) / "6.0-test"
            kernel.mkdir()
            (kernel / "pkgbase").write_text("linux")
            script = """
                source modules/05-desktop-packages.sh
                pacman() { return 0; }
                dkms() { echo 'nvidia/600, 6.0-test, x86_64: installed'; }
            """ + LOGGING + '\nverify_nvidia_modules "$1"\n'
            result = subprocess.run(
                ["bash", "-c", script, "test", directory], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_headers_cover_each_installed_kernel(self):
        with tempfile.TemporaryDirectory() as directory:
            modules = Path(directory)
            for version, base in (("one", "linux"), ("two", "linux-lts")):
                (modules / version).mkdir()
                (modules / version / "pkgbase").write_text(base + "\n")
            script = """
                source modules/05-desktop-packages.sh
                pacman() { return 0; }
            """ + LOGGING + '\nnvidia_kernel_headers "$1"\n'
            result = subprocess.run(
                ["bash", "-c", script, "test", directory], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(set(result.stdout.split()), {"linux-headers", "linux-lts-headers"})

    def test_missing_header_package_aborts_driver_setup(self):
        with tempfile.TemporaryDirectory() as directory:
            modules = Path(directory)
            (modules / "custom").mkdir()
            (modules / "custom/pkgbase").write_text("linux-custom")
            script = """
                source modules/05-desktop-packages.sh
                pacman() { [[ "$1" == "-Qq" && "$2" == linux-custom ]]; }
            """ + LOGGING + '\nnvidia_kernel_headers "$1"\n'
            result = subprocess.run(
                ["bash", "-c", script, "test", directory], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("linux-custom-headers", result.stderr)

    def test_no_detected_kernel_aborts_driver_setup(self):
        with tempfile.TemporaryDirectory() as directory:
            script = "source modules/05-desktop-packages.sh\n" + LOGGING + '\nnvidia_kernel_headers "$1"\n'
            result = subprocess.run(
                ["bash", "-c", script, "test", directory], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No installed kernel", result.stderr)

    def test_unbuilt_nvidia_module_fails_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            kernel = Path(directory) / "6.0-test"
            kernel.mkdir()
            (kernel / "pkgbase").write_text("linux")
            script = """
                source modules/05-desktop-packages.sh
                pacman() { return 0; }
                dkms() { echo 'nvidia/600, 6.0-test, x86_64: added'; }
            """ + LOGGING + '\nverify_nvidia_modules "$1"\n'
            result = subprocess.run(
                ["bash", "-c", script, "test", directory], cwd=ROOT,
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("6.0-test", result.stderr)

    def test_aur_build_directory_is_private_and_cleaned(self):
        with tempfile.TemporaryDirectory() as directory:
            script = """
                source modules/03-aur-helper.sh
                OPT_NON_INTERACTIVE=1
                is_helper_functional() { [[ -f "$HOME/helper-built" ]]; }
                git() {
                    local destination="${@: -1}"
                    [[ "$(stat -c %a "$(dirname "$destination")")" == 700 ]] || exit 20
                    echo "$(dirname "$destination")" > "$HOME/build-path"
                    mkdir "$destination"
                }
                makepkg() { touch "$HOME/helper-built"; }
            """ + LOGGING + "\nrun_aur_helper\n"
            result = subprocess.run(
                ["bash", "-c", script], cwd=ROOT,
                env={**os.environ, "HOME": directory, "TMPDIR": directory},
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(Path((Path(directory) / "build-path").read_text().strip()).exists())

    def test_failed_temporary_directory_creation_never_starts_an_aur_build(self):
        script = """
            source modules/03-aur-helper.sh
            OPT_NON_INTERACTIVE=1
            is_helper_functional() { return 1; }
            mktemp() { return 1; }
            git() { echo UNEXPECTED_CLONE; return 1; }
        """ + LOGGING + "\nrun_aur_helper\n"
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("UNEXPECTED_CLONE", result.stdout)


if __name__ == "__main__":
    unittest.main()
