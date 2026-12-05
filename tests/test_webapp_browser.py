import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "bin/nexora-webapp-browser"


class WebAppBrowserTests(unittest.TestCase):
    def launch(self, default, available=()):
        with tempfile.TemporaryDirectory() as directory:
            scripts = Path(directory)
            (scripts / "xdg-settings").write_text(f"#!/bin/sh\nprintf '%s\\n' '{default}'\n")
            (scripts / "xdg-open").write_text("#!/bin/sh\nprintf 'OPEN:%s\\n' \"$*\"\n")
            for browser in available:
                (scripts / browser).write_text(f"#!/bin/sh\nprintf 'APP:{browser}:%s\\n' \"$*\"\n")
            for path in scripts.iterdir():
                path.chmod(0o755)
            return subprocess.run(
                ["bash", str(LAUNCHER), "https://example.com/a?x=1"],
                env={**os.environ, "PATH": str(scripts) + ":/usr/bin"},
                capture_output=True, text=True,
            )

    def test_chromium_family_uses_app_mode(self):
        for desktop, browser in (("helium.desktop", "helium-browser"),
                                  ("chromium.desktop", "chromium"),
                                  ("brave-browser.desktop", "brave-browser")):
            with self.subTest(desktop=desktop):
                result = self.launch(desktop, (browser,))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"APP:{browser}:--app=https://example.com/a?x=1", result.stdout)

    def test_other_or_missing_browser_uses_default_handler(self):
        for desktop in ("firefox.desktop", "unknown-browser.desktop"):
            with self.subTest(desktop=desktop):
                result = self.launch(desktop)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("OPEN:https://example.com/a?x=1", result.stdout)

    def test_rejects_non_https_url(self):
        result = subprocess.run(
            ["bash", str(LAUNCHER), "file:///etc/passwd"], capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
