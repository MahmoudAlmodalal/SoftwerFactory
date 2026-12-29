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


class CandidateBrowserTest(unittest.TestCase):
    def prepare(self, html):
        import hashlib
        import subprocess
        import tempfile
        from quality_provider import LocalProvider
        from web_preview import StaticBrowser

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        page = root / "handover/index.html"
        page.parent.mkdir()
        page.write_bytes(html)
        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                 "-c", "core.hooksPath=/dev/null", *args], cwd=root, text=True,
            ).strip()
        git("init", "-q")
        git("add", ".")
        git("commit", "-qm", "test")
        sha = git("rev-parse", "HEAD")
        page.write_text("stale edit")
        provider = LocalProvider(root, "operator", lambda: {}, {}, None, fixture_only=True)
        return StaticBrowser(provider, sha, hashlib.sha256(html).hexdigest(), 2)

    def test_reject_active_page_or_stale_digest_before_launch(self):
        from unittest.mock import patch
        with patch("web_preview._chromium") as browser:
            for html in (b"<h1>Release 2</h1><script>alert(0)</script>",
                         b"<h1 onclick='x'>Release 2</h1>"):
                provider = self.prepare(html)
                with self.assertRaises(ValueError):
                    provider.check(provider.candidate, "browser")
            provider = self.prepare(b"<h1>Release 2</h1>")
            provider.index_sha256 = "a"*64
            with self.assertRaises(ValueError):
                provider.check(provider.candidate, "browser")
            browser.assert_not_called()

    @unittest.skipUnless(os.environ.get("AGENTC_BROWSER_TEST") == "1",
                         "opt-in offline Chromium smoke")
    def test_pinned_git_page_mask_cleanup_and_separate_journey(self):
        provider = self.prepare(b"<h1>Release 2</h1><p>Private test data</p>")
        candidate = provider.candidate
        self.assertTrue(provider.fixture_only)
        self.assertFalse(provider.check(candidate, "journey"))
        self.assertTrue(provider.check(candidate, "browser"))
        self.assertEqual(provider.page_errors(candidate), [])
        with provider.preview(candidate) as preview:
            self.assertTrue(preview.redacted_screenshot().startswith(b"\x89PNG"))
        self.assertTrue(provider.removed)
        self.assertIsNone(provider._result)
        with self.assertRaises(ValueError):
            provider.check(candidate, "browser")
