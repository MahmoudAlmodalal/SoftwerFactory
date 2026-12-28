import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from web_preview import SyntheticBrowser


class BrowserTest(unittest.TestCase):
    def test_reject_arbitrary_pages(self):
        with self.assertRaises(ValueError):
            SyntheticBrowser(None, "https://example.invalid")

    @unittest.skipUnless(os.environ.get("AGENTC_BROWSER_TEST") == "1",
                         "opt-in offline Chromium smoke")
    def test_journey_runtime_errors_and_cleanup(self):
        for case in ("working", "broken"):
            provider = SyntheticBrowser(None, case)
            candidate = provider.candidate
            self.assertEqual(provider.check(candidate, "journey"), case == "working")
            self.assertEqual(provider.check(candidate, "browser"), case == "working")
            self.assertCountEqual(provider.page_errors(candidate),
                                  [] if case == "working" else ["pageerror", "console-error"])
            with provider.preview(candidate) as preview:
                screenshot = preview.redacted_screenshot()
                self.assertTrue(screenshot.startswith(b"\x89PNG"))
                self.assertNotIn(b"TEST-GUEST-42", screenshot)
            self.assertTrue(provider.removed)
            with self.assertRaises(RuntimeError):
                provider.redacted_screenshot()
