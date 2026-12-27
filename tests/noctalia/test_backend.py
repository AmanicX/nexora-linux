"""Offline checks for the read-only launcher backend."""

import importlib.util
from io import BytesIO
import json
import pathlib
import signal
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
FILE = ROOT / "configs/noctalia/plugins/apex/package-manager/backend.py"
SPEC = importlib.util.spec_from_file_location("noctalia_package_backend", FILE)
backend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backend)


class SearchTests(unittest.TestCase):
    @patch.object(backend, "installed", return_value={"btop", "fzf"})
    def test_tui_catalog_excludes_installed_apps(self, _installed):
        names = [row["name"] for row in backend.search("install", "tui", "")]
        self.assertNotIn("btop", names)
        self.assertNotIn("fzf", names)
        self.assertIn("htop", names)

    @patch.object(backend, "installed", return_value={"btop"})
    def test_remove_tui_only_lists_installed_apps(self, _installed):
        self.assertEqual(
            [row["name"] for row in backend.search("remove", "tui", "")],
            ["btop"],
        )

    @patch.object(backend, "installed", return_value=set())
    @patch.object(backend, "command")
    def test_unsafe_search_is_never_passed_to_a_shell(self, command, _installed):
        self.assertEqual(backend.search("install", "aur", "; rm -rf /"), [])
        command.assert_not_called()

    @patch.object(backend, "installed", return_value={"already-there"})
    @patch.object(backend, "command")
    def test_search_filters_existing_packages(self, command, _installed):
        command.return_value.returncode = 0
        command.return_value.stdout = "already-there\nnew-package\n"
        self.assertEqual(
            [row["name"] for row in backend.search("install", "repo", "new")],
            ["new-package"],
        )
        command.assert_called_once_with("pacman", "-Ssq", "new")

    @patch.object(backend, "installed", return_value={"firefox"})
    @patch.object(backend, "command")
    def test_empty_repo_query_shows_available_apps(self, command, _installed):
        command.return_value.returncode = 0
        command.return_value.stdout = "firefox\nvlc\ngimp\n"
        self.assertEqual(
            [row["name"] for row in backend.search("install", "repo", "")],
            ["vlc", "gimp"],
        )
        command.assert_called_once_with("pacman", "-Slq")

    @patch.object(backend, "installed", return_value={"vlc", "paru-bin", "gimp"})
    @patch.object(backend, "installed_apps", return_value={"vlc", "paru-bin"})
    @patch.object(backend, "installed_foreign_explicit", return_value={"paru-bin"})
    def test_remove_lists_only_desktop_apps_including_foreign(self, _foreign, _apps, _installed):
        self.assertEqual(
            [row["name"] for row in backend.search("remove", "packages", "")],
            ["paru-bin", "vlc"],
        )

    @patch.object(backend, "installed", return_value={"vlc", "oh-my-posh-bin", "build-dependency"})
    @patch.object(backend, "installed_apps", return_value={"vlc"})
    @patch.object(backend, "installed_foreign_explicit", return_value={"oh-my-posh-bin"})
    def test_remove_includes_explicit_aur_without_desktop_file(self, _foreign, _apps, _installed):
        rows = backend.search("remove", "packages", "")
        self.assertEqual([row["name"] for row in rows], ["oh-my-posh-bin", "vlc"])
        self.assertEqual(rows[0]["subtitle"], "Installed AUR/foreign package")
        self.assertEqual([row["name"] for row in backend.search("remove", "packages", "posh")],
                         ["oh-my-posh-bin"])

    @patch.object(backend, "command")
    def test_foreign_explicit_uses_pacman_database(self, command):
        command.return_value.returncode = 0
        command.return_value.stdout = "oh-my-posh-bin\nparu-bin\n"
        self.assertEqual(backend.installed_foreign_explicit(), {"oh-my-posh-bin", "paru-bin"})
        command.assert_called_once_with("pacman", "-Qqme")

    @patch.object(backend, "command")
    def test_desktop_app_detection_excludes_libraries(self, command):
        command.return_value.returncode = 0
        command.return_value.stdout = (
            "vlc /usr/share/applications/vlc.desktop\n"
            "vlc /usr/lib/libvlc.so\n"
            "glibc /usr/share/doc/glibc/readme\n"
        )
        self.assertEqual(backend.installed_apps(), {"vlc"})

    @patch.object(backend, "installed", return_value=set())
    @patch.object(backend, "command")
    def test_exact_package_match_is_first(self, command, _installed):
        command.return_value.returncode = 0
        command.return_value.stdout = "libvlc\nvlc-plugin-alsa\nvlc\n"
        self.assertEqual(
            backend.search("install", "repo", "vlc")[0]["name"],
            "vlc",
        )

    @patch.object(backend, "fetch_favicon", return_value=None)
    def test_webapp_is_managed_and_removed_only_by_its_own_id(self, _favicon):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(backend, "webapp_dir", return_value=pathlib.Path(directory)):
                backend.apply("install", "web", "Example", "https://example.com/a?x=1%20b")
                apps = backend.webapps()
                self.assertEqual(len(apps), 1)
                self.assertEqual(apps[0]["name"], "Example")
                entry = pathlib.Path(directory) / apps[0]["subtitle"]
                self.assertIn('nexora-webapp-browser "https://example.com/a?x=1%%20b"', entry.read_text())
                backend.apply("remove", "web", "Example", entry.name)
                self.assertFalse(entry.exists())

    def test_webapp_rejects_non_https_and_unmanaged_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(backend, "webapp_dir", return_value=pathlib.Path(directory)):
                with self.assertRaises(ValueError):
                    backend.apply("install", "web", "Example", "file:///etc/passwd")
                foreign = pathlib.Path(directory) / "apex-webapp-0000000000000000.desktop"
                foreign.write_text("[Desktop Entry]\nName=Someone else's app\n")
                with self.assertRaises(ValueError):
                    backend.apply("remove", "web", "Someone else's app", foreign.name)
                self.assertTrue(foreign.exists())

    def test_migrate_only_provider_webapps_and_keep_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            owned = root / "apex-webapp-0000000000000000.desktop"
            original = (
                "[Desktop Entry]\nName=Example\n"
                'Exec=helium-browser --app="https://example.com/a%%20b"\n'
                "X-Apex-Managed=true\n"
            )
            owned.write_text(original)
            foreign = root / "apex-webapp-1111111111111111.desktop"
            foreign.write_text(original.replace("X-Apex-Managed=true", "X-Apex-Managed=false"))
            with patch.object(backend, "webapp_dir", return_value=root):
                backend.migrate_webapps()
                backend.migrate_webapps()
            self.assertIn('nexora-webapp-browser "https://example.com/a%%20b"', owned.read_text())
            self.assertEqual(owned.with_suffix(".desktop.browser-backup").read_text(), original)
            self.assertEqual(foreign.read_text(), original.replace("X-Apex-Managed=true", "X-Apex-Managed=false"))

    def test_migrate_previous_webkit_shortcut(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            entry = root / "apex-webapp-0123456789abcdef.desktop"
            entry.write_text(
                "[Desktop Entry]\nName=Example\n"
                'Exec=/home/apex/.local/bin/eva-webapp --id=0123456789abcdef --url="https://example.com"\n'
                "X-Apex-Managed=true\n"
            )
            with patch.object(backend, "webapp_dir", return_value=root):
                backend.migrate_webapps()
            self.assertIn('nexora-webapp-browser "https://example.com"', entry.read_text())

    def test_migrate_eva_browser_shortcut_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            entry = root / "apex-webapp-0123456789abcdef.desktop"
            original = (
                "[Desktop Entry]\nName=Example\n"
                'Exec=/home/apex/.local/bin/eva-webapp-browser "https://example.com"\n'
                "X-Apex-Managed=true\n"
            )
            entry.write_text(original)
            with patch.object(backend, "webapp_dir", return_value=root):
                backend.migrate_webapps()
                backend.migrate_webapps()
            self.assertIn('nexora-webapp-browser "https://example.com"', entry.read_text())
            self.assertEqual(entry.with_suffix(".desktop.browser-backup").read_text(), original)

    def test_webapp_writes_and_removes_site_icon(self):
        image = BytesIO()
        Image.new("RGBA", (32, 32), (50, 100, 150, 255)).save(image, format="PNG")
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            with patch.object(backend, "webapp_dir", return_value=root / "applications"):
                with patch.object(backend, "fetch_favicon", return_value=image.getvalue()):
                    backend.apply("install", "web", "Example", "https://example.com")
                app = backend.webapps()[0]
                desktop = root / "applications" / app["subtitle"]
                icon = root / "icons" / app["subtitle"].replace(".desktop", ".png")
                self.assertIn(f"Icon={icon}", desktop.read_text())
                self.assertTrue(icon.is_file())
                backend.apply("remove", "web", app["name"], app["subtitle"])
                self.assertFalse(icon.exists())

    def test_custom_icon_overrides_site_icon(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            source = root / "custom.png"
            Image.new("RGB", (32, 32), (4, 8, 16)).save(source)
            with patch.object(backend, "webapp_dir", return_value=root / "applications"):
                with patch.object(backend, "fetch_favicon") as fetch:
                    backend.apply("install", "web", "Example", "https://example.com", str(source))
                    fetch.assert_not_called()
                self.assertEqual(len(backend.webapps()), 1)

    @patch.object(backend.socket, "getaddrinfo")
    def test_favicon_download_rejects_private_destinations(self, addresses):
        addresses.return_value = [(None, None, None, None, ("127.0.0.1", 443))]
        self.assertFalse(backend.public_https("https://localhost/favicon.ico"))
        with self.assertRaises(ValueError):
            backend.PublicHttpsRedirects().redirect_request(
                None, None, 302, "redirect", {}, "https://localhost/favicon.ico"
            )

    @patch.object(backend, "fetch_favicon")
    def test_refresh_existing_generic_web_icon(self, fetch):
        image = BytesIO()
        Image.new("RGBA", (16, 16), (8, 16, 32, 255)).save(image, format="PNG")
        fetch.return_value = image.getvalue()
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            entry = "apex-webapp-0000000000000000.desktop"
            applications = root / "applications"
            applications.mkdir()
            desktop = applications / entry
            desktop.write_text(
                "[Desktop Entry]\nName=Example\n"
                'Exec=helium-browser --app="https://example.com"\n'
                "Icon=web-browser\nX-Apex-Managed=true\n"
            )
            with patch.object(backend, "webapp_dir", return_value=applications):
                self.assertTrue(backend.refresh_managed_icon(entry))
                self.assertIn("Icon=" + str(root / "icons"), desktop.read_text())
                self.assertFalse(backend.refresh_managed_icon(entry))

    def test_webapp_ignores_symlinks_even_when_marked_managed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            with patch.object(backend, "webapp_dir", return_value=root):
                target = root / "other.desktop"
                target.write_text("[Desktop Entry]\nName=Other\nX-Apex-Managed=true\n")
                link = root / "apex-webapp-0000000000000000.desktop"
                link.symlink_to(target)
                self.assertEqual(backend.webapps(), [])
                with self.assertRaises(ValueError):
                    backend.apply("remove", "web", "Other", link.name)
                self.assertTrue(target.exists())

    @patch.object(backend.subprocess, "Popen")
    @patch.object(backend, "installed", return_value=set())
    @patch.object(backend, "aur_helper", return_value="paru")
    def test_aur_install_skips_review_and_confirmation(self, _helper, _installed, popen):
        popen.return_value.wait.return_value = 0
        backend.apply("install", "aur", "example-bin", "")
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], [
            "paru", "-S", "--aur", "--needed", "--noconfirm",
            "--sudo", "pkexec", "--skipreview", "--noupgrademenu",
            "--nosudoloop", "--", "example-bin",
        ])
        self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(popen.call_args.kwargs["stderr"], subprocess.STDOUT)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    @patch.object(backend.shutil, "which", side_effect=lambda name: "/usr/bin/yay" if name == "yay" else None)
    @patch.object(backend.subprocess, "Popen")
    @patch.object(backend, "installed", return_value=set())
    def test_yay_install_avoids_interactive_menus(self, _installed, popen, _which):
        popen.return_value.wait.return_value = 0
        backend.apply("install", "aur", "example-bin", "")
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], [
            "yay", "-S", "--aur", "--needed", "--noconfirm", "--sudo", "pkexec",
            "--answerclean", "None", "--answerdiff", "None",
            "--answeredit", "None", "--answerupgrade", "None",
            "--cleanmenu=false", "--diffmenu=false", "--editmenu=false",
            "--", "example-bin",
        ])
        with patch.object(backend, "command") as command:
            command.return_value.returncode = 0
            command.return_value.stdout = "example-bin\n"
            self.assertEqual(backend.search("install", "aur", "exam")[0]["name"], "example-bin")
            command.assert_any_call("yay", "-Ssq", "--aur", "exam")

    @patch.object(backend, "installed", return_value=set())
    def test_aur_failure_reports_captured_output_without_terminal(self, _installed):
        with tempfile.TemporaryDirectory() as directory:
            helper = pathlib.Path(directory) / "fake-aur-helper"
            helper.write_text("#!/bin/sh\nprintf 'build failed offline\\n' >&2\nexit 1\n")
            helper.chmod(0o700)
            with patch.object(backend, "aur_helper", return_value=str(helper)):
                with self.assertRaisesRegex(RuntimeError, "build failed offline"):
                    backend.apply("install", "aur", "example-bin", "")
        self.assertIsNone(backend.ACTIVE_CHILD)

    def test_quoted_batch_install_uses_single_repo_transaction(self):
        with patch.object(backend, "installed", return_value={"already-there"}), \
             patch.object(backend.subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 0
            backend.apply(
                "install", "repo", '"firefox" "already-there" "vlc"', ""
            )
            self.assertEqual(popen.call_args.args[0], [
                "pkexec", "pacman", "-S", "--needed", "--noconfirm",
                "--", "firefox", "vlc",
            ])

    def test_quoted_batch_aur_install_uses_single_helper_transaction(self):
        with patch.object(backend, "installed", return_value=set()), \
             patch.object(backend, "aur_helper", return_value="paru"), \
             patch.object(backend.subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 0
            backend.apply("install", "aur", '"example-bin" "second-git"', "")
            self.assertEqual(popen.call_args.args[0][-3:], [
                "--", "example-bin", "second-git",
            ])

    def test_multi_target_search_produces_batch_row(self):
        with patch.object(backend, "installed", return_value={"already-there"}):
            rows = backend.search(
                "install", "repo", '"firefox" "already-there" "vlc"'
            )
        self.assertEqual(rows[0]["targets"], ["firefox", "vlc"])
        self.assertEqual(rows[0]["name"], "firefox vlc")

    def test_bad_batch_names_rejected_before_spawning(self):
        for text in ('"firefox" "--remove"', '"firefox', '"firefox" "bad/name"'):
            with self.subTest(text=text), \
                 patch.object(backend, "installed", return_value=set()), \
                 patch.object(backend.subprocess, "Popen") as popen:
                with self.assertRaises(ValueError):
                    backend.apply("install", "repo", text, "")
                popen.assert_not_called()

    def test_invalid_tui_name_still_rejected_before_spawning(self):
        with patch.object(backend.subprocess, "Popen") as popen:
            with self.assertRaises(ValueError):
                backend.apply("install", "tui", "--bad", "")
            popen.assert_not_called()

    def test_repo_details_expose_download_size_and_description(self):
        result = subprocess.CompletedProcess(
            [], 0, "Name : vlc\nVersion : 3.0\n"
                   "Description : Media player\nDownload Size : 11.45 MiB\n"
                   "Installed Size : 34.1 MiB\n", ""
        )
        with patch.object(backend, "command", return_value=result):
            self.assertEqual(backend.package_details("repo", ["vlc"]), [{
                "name": "vlc", "version": "3.0", "description": "Media player",
                "download": "11.45 MiB", "installed_size": "34.1 MiB",
            }])

    def test_repo_plan_measures_real_cache_bytes_including_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = pathlib.Path(directory)
            output = (
                "vlc|1.0|2048|https://mirror.test/vlc-1.0-x86_64.pkg.tar.zst\n"
                "libfoo|2.0|1024|https://mirror.test/libfoo-2.0-x86_64.pkg.tar.zst\n"
                "cached|1.0|0|file:///var/cache/pacman/pkg/cached-1.0-x86_64.pkg.tar.zst\n"
            )
            def command(*args):
                if args[0] == "pacman-conf":
                    return subprocess.CompletedProcess(args, 0, str(cache) + "\n", "")
                return subprocess.CompletedProcess(args, 0, output, "")
            with patch.object(backend, "command", side_effect=command) as runner:
                plan = backend.repo_download_plan(["vlc"])
            self.assertEqual(runner.call_args_list[0].args[:4],
                             ("pacman", "-Sp", "--needed", "--print-format"))
            self.assertEqual(plan.snapshot(), {
                "download_bytes": 0, "download_total": 3072,
                "download_files_done": 0, "download_files_total": 2,
            })
            (cache / "vlc-1.0-x86_64.pkg.tar.zst.part").write_bytes(b"x" * 512)
            self.assertEqual(plan.snapshot()["download_bytes"], 512)
            (cache / "vlc-1.0-x86_64.pkg.tar.zst").write_bytes(b"x" * 2048)
            (cache / "libfoo-2.0-x86_64.pkg.tar.zst").write_bytes(b"y" * 1024)
            self.assertEqual(plan.snapshot()["download_files_done"], 2)
            self.assertEqual(plan.snapshot()["download_bytes"], 3072)

    def test_repo_plan_does_not_count_archive_cached_before_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = pathlib.Path(directory)
            (cache / "chromium-1-x86_64.pkg.tar.zst").write_bytes(b"x" * 2048)
            plan = backend.RepoDownloadPlan([
                ("chromium-1-x86_64.pkg.tar.zst", 2048),
                ("dependency-1-x86_64.pkg.tar.zst", 1024),
            ], [cache])
            self.assertEqual(plan.snapshot(), {
                "download_bytes": 0, "download_total": 1024,
                "download_files_done": 0, "download_files_total": 1,
            })
            (cache / "dependency-1-x86_64.pkg.tar.zst.part").write_bytes(b"x" * 400)
            self.assertEqual(plan.snapshot()["download_bytes"], 400)

    def test_repo_plan_does_not_call_resumed_bytes_new_download(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = pathlib.Path(directory)
            partial = cache / "browser-1-x86_64.pkg.tar.zst.part"
            partial.write_bytes(b"x" * 400)
            plan = backend.RepoDownloadPlan([
                ("browser-1-x86_64.pkg.tar.zst", 1000),
            ], [cache])
            self.assertEqual(plan.snapshot()["download_total"], 600)
            self.assertEqual(plan.snapshot()["download_bytes"], 0)
            partial.write_bytes(b"x" * 700)
            self.assertEqual(plan.snapshot()["download_bytes"], 300)
            (cache / "browser-1-x86_64.pkg.tar.zst").write_bytes(b"x" * 1000)
            self.assertEqual(plan.snapshot()["download_bytes"], 600)

    def test_repo_download_plan_falls_back_when_metadata_is_unavailable(self):
        with patch.object(backend, "command", return_value=subprocess.CompletedProcess(
            [], 1, "", "repository unavailable"
        )):
            self.assertIsNone(backend.repo_download_plan(["vlc"]))

    def test_pacman_tty_total_updates_live_bytes_and_file_count(self):
        with tempfile.TemporaryDirectory() as directory:
            plan = backend.RepoDownloadPlan([
                ("fmt-1-x86_64.pkg.tar.zst", 1024),
                ("scrcpy-1-x86_64.pkg.tar.zst", 3072),
            ], [pathlib.Path(directory)])
            transfer = backend.PacmanTransfer(plan)
            transfer.feed("\x1b[?25l:: Retrieving packages...\r")
            self.assertNotIn("download_source", transfer.snapshot())
            transfer.feed("Total (1/2)  1.0 KiB  20 KiB/s 00:02 [##] 2")
            transfer.feed("5%\r\x1b[1A\x1b[KTotal (2/2) 4.0 KiB 50 KiB/s 00:01 [####] 75%\r")
            self.assertEqual(transfer.snapshot()["download_bytes"], 3072)
            self.assertEqual(transfer.snapshot()["download_files_done"], 2)
            self.assertEqual(transfer.snapshot()["download_source"], "pacman")
            transfer.feed(":: checking package integrity... 100%\n")
            self.assertEqual(transfer.snapshot()["download_bytes"], 3072)
            transfer.feed("Total (2/2) 4.0 KiB 50 KiB/s 00:01 [#####] 100%\r")
            self.assertEqual(transfer.snapshot()["download_bytes"], 4096)

    def test_pacman_tty_single_package_ignores_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            plan = backend.RepoDownloadPlan([
                ("scrcpy-1-x86_64.pkg.tar.zst", 2048),
            ], [pathlib.Path(directory)])
            transfer = backend.PacmanTransfer(plan)
            transfer.feed("scrcpy-1-x86_64 1.0 KiB [#####] 50%\r")
            transfer.feed("scrcpy-1-x86_64.pkg.tar.zst.sig 300 B [#####] 100%\r")
            self.assertEqual(transfer.snapshot()["download_bytes"], 1024)
            self.assertEqual(transfer.snapshot()["download_files_done"], 0)

    def test_phase_updates_reflect_installer_output(self):
        self.assertEqual(
            backend.operation_phase("==> Starting build()...", "aur"),
            "Building AUR packages…",
        )
        self.assertEqual(
            backend.operation_phase(":: Downloading foo", "repo"),
            "Downloading packages…",
        )
        self.assertEqual(
            backend.operation_phase("(1/2) installing vlc", "repo"),
            "Installing vlc…",
        )
        self.assertEqual(
            backend.operation_phase(":: Running post-transaction hooks...\n"
                                    "(1/3) Arming ConditionNeedsUpdate...", "repo"),
            "Finishing package hooks…",
        )

    def test_count_only_completed_selected_package_steps(self):
        progress = backend.PackageProgress(["vlc", "firefox"])
        self.assertEqual(progress.feed("(1/3) installing libvlc\n(2/3) install"), 0)
        self.assertEqual(progress.feed("ing vlc\n"), 0)
        self.assertEqual(progress.feed("(3/3) installing firefox\n"), 1)
        self.assertEqual(progress.completed, {"vlc"})
        self.assertEqual(progress.transaction_done, 2)
        self.assertEqual(progress.transaction_total, 3)
        # The last step does not count until the backend reports success.
        self.assertEqual(progress.feed(":: Running post-transaction hooks...\n"), 1)

    def test_repeated_pacman_redraw_does_not_count_install_step_twice(self):
        progress = backend.PackageProgress(["scrcpy"])
        progress.feed("(1/2) installing dependency 10%\r")
        progress.feed("(1/2) installing dependency 70%\r(2/2) installing scrcpy\n")
        self.assertEqual(progress.transaction_done, 1)
        progress.feed("(1/2) Running post-transaction hooks...\n")
        self.assertEqual(progress.transaction_done, 2)
        self.assertEqual(progress.feed("(2/2) Updating desktop database...\n"), 0)

    def test_real_process_reports_selected_install_progress(self):
        with tempfile.TemporaryDirectory() as directory:
            script = pathlib.Path(directory) / "simulate.py"
            script.write_text(
                "print('(1/3) installing dependency', flush=True)\n"
                "print('(2/3) installing vlc', flush=True)\n"
                "print('x' * 9000, flush=True)\n"
                "print('(3/3) installing firefox', flush=True)\n"
            )
            status = pathlib.Path(directory) / "operation-test.json"
            with patch.object(backend, "repo_download_plan", return_value=None):
                backend.run_package_command(
                    ["python3", str(script)], status, selected=["vlc", "firefox"],
                )
            import json
            result = json.loads(status.read_text())
            self.assertEqual(result["progress_done"], 1)
            self.assertEqual(result["progress_total"], 2)
            self.assertLess(result["progress_done"], result["progress_total"])

    def test_real_tty_reports_live_transfer_before_child_finishes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            script = root / "transfer.py"
            script.write_text(
                "import sys, time\n"
                "assert sys.stdout.isatty()\n"
                "print(':: Retrieving packages...', flush=True)\n"
                "print('Total (1/2) 1.0 KiB [###] 25%', end='\\r', flush=True)\n"
                "time.sleep(0.7)\n"
                "print('Total (2/2) 3.0 KiB [###] 75%', end='\\r', flush=True)\n"
                "time.sleep(0.7)\n"
                "print('(1/2) installing dependency', flush=True)\n"
                "print('(2/2) installing scrcpy', flush=True)\n"
            )
            plan = backend.RepoDownloadPlan([
                ("dependency-1-x86_64.pkg.tar.zst", 1024),
                ("scrcpy-1-x86_64.pkg.tar.zst", 3072),
            ], [root])
            status = root / "operation-test.json"
            with patch.object(backend, "repo_download_plan", return_value=plan), \
                 patch.object(backend, "write_status", wraps=backend.write_status) as writes:
                backend.run_package_command(
                    ["python3", str(script)], status, selected=["scrcpy"],
                )
            transfer_updates = [
                call.kwargs for call in writes.call_args_list
                if call.kwargs.get("download_source") == "pacman"
            ]
            self.assertTrue(any(
                update["download_bytes"] == 1024 and update["download_files_done"] == 1
                for update in transfer_updates
            ))
            self.assertTrue(any(update["download_bytes"] == 3072 for update in transfer_updates))
            self.assertTrue(any(
                update.get("packages_done") == 1 and update.get("packages_total") == 2
                for update in transfer_updates
            ))

    def test_cancel_terminates_aur_build_process_group(self):
        child = unittest.mock.Mock(pid=4242)
        child.poll.return_value = None
        with patch.object(backend.os, "getpgid", return_value=4242), \
             patch.object(backend.os, "killpg") as killpg:
            backend.ACTIVE_CHILD = child
            backend.ACTIVE_AUR = True
            try:
                with self.assertRaises(backend.Cancelled):
                    backend.on_cancel(signal.SIGTERM, None)
                killpg.assert_called_once_with(4242, signal.SIGTERM)
            finally:
                backend.ACTIVE_CHILD = None
                backend.ACTIVE_AUR = False

    def test_cancel_does_not_orphan_privileged_pacman(self):
        child = unittest.mock.Mock(pid=4242)
        child.poll.return_value = None
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "operation.json"
            backend.ACTIVE_CHILD = child
            backend.ACTIVE_STATUS_PATH = path
            backend.ACTIVE_AUR = False
            try:
                backend.on_cancel(signal.SIGTERM, None)
                self.assertEqual(json.loads(path.read_text())["status"], "running")
                self.assertIn("wait for it to finish", path.read_text())
                child.terminate.assert_not_called()
            finally:
                backend.ACTIVE_CHILD = None
                backend.ACTIVE_STATUS_PATH = None

    @patch.object(backend.shutil, "which", return_value=None)
    def test_missing_aur_helper_gives_clear_error(self, _which):
        with self.assertRaisesRegex(RuntimeError, "paru or yay"):
            backend.aur_helper()

    @patch.object(backend.subprocess, "Popen")
    @patch.object(backend, "installed", return_value={"installed-package"})
    def test_remove_cleans_unused_dependencies(self, _installed, popen):
        popen.return_value.wait.return_value = 0
        backend.apply("remove", "repo", "installed-package", "")
        self.assertEqual(
            popen.call_args.args[0],
            ["pkexec", "pacman", "-Rns", "--noconfirm", "--", "installed-package"],
        )

    @patch.object(backend.subprocess, "Popen")
    @patch.object(backend, "installed", return_value=set())
    def test_repo_install_uses_graphical_polkit_agent(self, _installed, popen):
        popen.return_value.wait.return_value = 0
        backend.apply("install", "repo", "vlc", "")
        self.assertEqual(
            popen.call_args.args[0],
            ["pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", "vlc"],
        )

    @patch.object(backend, "installed", return_value={"important"})
    def test_package_removal_requires_existing_target(self, _installed):
        with self.assertRaises(ValueError):
            backend.apply("remove", "repo", "not-installed", "")

    def test_cancel_before_backend_writes_status(self):
        with tempfile.TemporaryDirectory() as directory:
            status = pathlib.Path(directory) / "operation-test.json"
            backend.cancel(str(status))
            self.assertTrue(status.with_suffix(".cancel").exists())


if __name__ == "__main__":
    unittest.main()
