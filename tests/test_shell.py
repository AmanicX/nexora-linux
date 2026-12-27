import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ShellConfigTests(unittest.TestCase):
    def test_shipped_shell_parses_and_theme_is_json(self):
        result = subprocess.run(
            ["zsh", "-n", str(ROOT / "configs/zsh/zshrc")],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        json.loads((ROOT / "configs/ohmyposh/1_shell.omp.json").read_text())

    def test_installer_preserves_existing_zshrc_and_installs_theme(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / ".zshrc").write_text("# my own configuration\n")
            script = """
                set -Eeuo pipefail
                source modules/06-desktop-config.sh
                step_info() { :; }
                step_success() { :; }
                install_shell_config
            """
            result = subprocess.run(
                ["bash", "-c", script], cwd=ROOT, env={"HOME": directory, "PATH": "/usr/bin:/bin"},
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((home / ".zshrc").read_text(), "# my own configuration\n")
            self.assertTrue((home / ".config/ohmyposh/1_shell.omp.json").is_file())

    def test_installer_sets_up_new_zshrc(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                ["bash", "-c", "set -Eeuo pipefail; source modules/06-desktop-config.sh; step_info() { :; }; step_success() { :; }; install_shell_config"],
                cwd=ROOT, env={"HOME": directory, "PATH": "/usr/bin:/bin"},
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("oh-my-posh init zsh", (Path(directory) / ".zshrc").read_text())
            self.assertIn("ohmyposh/current.omp.json", (Path(directory) / ".zshrc").read_text())

    def test_provider_installer_upgrades_only_managed_prompt_block(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            old = (ROOT / "configs/zsh/zshrc").read_text().replace(
                '''if command -v oh-my-posh >/dev/null 2>&1; then
  posh_theme="$HOME/.config/ohmyposh/current.omp.json"
  [[ -r "$posh_theme" ]] || posh_theme="$HOME/.config/ohmyposh/1_shell.omp.json"
  [[ -r "$posh_theme" ]] && eval "$(oh-my-posh init zsh --config "$posh_theme")"
  unset posh_theme
fi''',
                '''if command -v oh-my-posh >/dev/null 2>&1 &&
   [[ -r "$HOME/.config/ohmyposh/1_shell.omp.json" ]]; then
  eval "$(oh-my-posh init zsh --config "$HOME/.config/ohmyposh/1_shell.omp.json")"
fi''',
            )
            (home / ".zshrc").write_text(old + "\n# personal alias\n")
            result = subprocess.run(
                ["bash", str(ROOT / "bin/nexora-noctalia-package-manager-install")],
                env={"HOME": directory, "PATH": "/usr/bin:/bin"}, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            updated = (home / ".zshrc").read_text()
            self.assertIn("ohmyposh/current.omp.json", updated)
            self.assertIn("# personal alias", updated)

    def test_current_palette_is_shipped_with_portable_settings(self):
        settings = (ROOT / "configs/noctalia/settings.toml").read_text()
        self.assertIn('community_palette = "Oasis Abyss"', settings)
        self.assertIn('source = "community"', settings)
        self.assertNotIn("/home/apex", settings)
        palette = json.loads((ROOT / "configs/noctalia/community-palettes/Oasis%20Abyss.json").read_text())
        self.assertEqual(palette["version"], 2)
        self.assertEqual(palette["dark"]["primary"], "#D06666")

    def test_package_manager_deploys_into_normal_profile(self):
        import tomllib
        with tempfile.TemporaryDirectory() as directory:
            env = {"HOME": directory, "PATH": "/usr/bin:/bin"}
            script = ROOT / "bin/nexora-noctalia-package-manager-install"
            result = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            config = tomllib.loads((Path(directory) / ".config/noctalia/config.toml").read_text())
            self.assertEqual(config["plugins"]["enabled"], [
                "apex/package-manager", "apex/greeter", "apex/winexe", "apex/customization"
            ])
            self.assertTrue(config["shell"]["polkit_agent"])
            self.assertEqual(config["shell"]["panel"]["transparency_mode"], "solid")
            self.assertTrue(config["plugin_settings"]["apex/package-manager"]["enable_changes"])
            plugin = Path(directory) / ".local/share/noctalia/plugins/apex/package-manager"
            self.assertTrue((plugin / "backend.py").is_file())
            self.assertTrue((plugin / "installer_window.py").is_file())
            self.assertTrue((plugin / "packager.luau").is_file())
            provider = (plugin / "provider.luau").read_text()
            self.assertIn('id = "winexe"', provider)
            self.assertIn('winexeDir() .. "window.py"', provider)
            self.assertIn('winexeDir() .. "backend.py"', provider)
            manifest = (plugin / "plugin.toml").read_text()
            self.assertIn('prefix = "packager"', manifest)
            self.assertNotIn('prefix = "install"', manifest)
            self.assertNotIn('prefix = "remove"', manifest)
            self.assertFalse((plugin / "confirm.luau").exists())
            self.assertTrue((plugin.parent / "greeter/greeter.luau").is_file())
            self.assertTrue((plugin.parent / "winexe/portal_chooser.py").is_file())
            self.assertTrue((plugin.parent / "customization/terminal_theme.py").is_file())
            self.assertIn('prefix = "customization"', (plugin.parent / "customization/plugin.toml").read_text())
            customization = (plugin.parent / "customization/customization.luau").read_text()
            self.assertIn('query = "greeter "', customization)
            self.assertIn('query = "terminal "', customization)
            self.assertNotIn("[[launcher_provider]]", (plugin.parent / "greeter/plugin.toml").read_text())
            self.assertNotIn("[[launcher_provider]]", (plugin.parent / "winexe/plugin.toml").read_text())
            self.assertTrue((Path(directory) / ".local/bin/nexora-webapp-browser").is_file())
            self.assertTrue((Path(directory) / ".local/bin/nexora-winexe-open").is_file())
            exe_handler = (Path(directory) / ".local/share/applications/nexora-winexe-open.desktop").read_text()
            self.assertIn("MimeType=application/x-dosexec;application/x-msdownload;", exe_handler)
            self.assertIn("nexora-winexe-open", exe_handler)
            defaults = (Path(directory) / ".config/mimeapps.list").read_text()
            self.assertIn("application/x-dosexec=nexora-winexe-open.desktop", defaults)
            self.assertIn(
                "application/vnd.microsoft.portable-executable=nexora-winexe-open.desktop",
                defaults,
            )
            custom = Path(directory) / ".local/share/applications/custom-exe.desktop"
            custom.write_text(
                "[Desktop Entry]\nType=Application\nName=Other EXE handler\n"
                "Exec=/usr/bin/true %f\nMimeType=application/x-dosexec;\n"
            )
            subprocess.run(
                ["xdg-mime", "default", custom.name, "application/x-dosexec"],
                env=env, check=True,
            )
            portal = Path(directory) / ".config/xdg-desktop-portal/niri-portals.conf"
            self.assertIn("FileChooser=luciole;gtk;", portal.read_text())
            again = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn("updated", again.stdout)
            self.assertIn(
                "application/x-dosexec=custom-exe.desktop",
                (Path(directory) / ".config/mimeapps.list").read_text(),
            )

    def test_existing_managed_registry_gains_plugins_without_losing_settings(self):
        import tomllib
        with tempfile.TemporaryDirectory() as directory:
            env = {"HOME": directory, "PATH": "/usr/bin:/bin"}
            script = ROOT / "bin/nexora-noctalia-package-manager-install"
            path = Path(directory) / ".config/noctalia/config.toml"
            self.assertEqual(subprocess.run(["bash", str(script)], env=env).returncode, 0)
            original = path.read_text().replace(
                'enabled = ["apex/package-manager", "apex/greeter", "apex/winexe", "apex/customization"]',
                'enabled = ["apex/package-manager"]',
            )
            path.write_text(original + '\n[extra]\ncustom = "preserved"\n')
            result = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            config = tomllib.loads(path.read_text())
            self.assertEqual(config["plugins"]["enabled"], [
                "apex/package-manager", "apex/greeter", "apex/winexe", "apex/customization"
            ])
            self.assertEqual(config["extra"]["custom"], "preserved")

    def test_current_wallpaper_is_bundled(self):
        settings = (ROOT / "configs/noctalia/settings.toml").read_text()
        self.assertIn("wallpaperflare.com_wallpaper(22).jpg", settings)
        self.assertTrue((ROOT / "assets/wallpapers/wallpaperflare.com_wallpaper(22).jpg").is_file())

    def test_niri_requests_no_extra_client_side_titlebars(self):
        config = (ROOT / "configs/niri/config.kdl").read_text()
        self.assertIn("\nprefer-no-csd\n", config)

    def test_spotify_launcher_checks_cef_before_preloading(self):
        launcher = ROOT / "bin/nexora-spotify-frameless"
        result = subprocess.run(["bash", "-n", str(launcher)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        script = launcher.read_text()
        self.assertIn('"$build_id" == "$(<"$expected")"', script)
        self.assertIn('exec /usr/bin/spotify "$@"', script)


if __name__ == "__main__":
    unittest.main()
