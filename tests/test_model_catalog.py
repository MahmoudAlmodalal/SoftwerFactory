"""Model selection through the catalog with disposable, offline host fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from model_catalog import catalog, validate_model


class ModelCatalog(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)

    def test_codex_local_choices_supersede_fallback_and_exclude_hidden_models(self):
        cache = self.home / ".codex/models_cache.json"
        cache.parent.mkdir()
        cache.write_text(json.dumps({"models": [
            {"slug": "custom-1", "visibility": "list"},
            {"slug": "internal", "visibility": "hide"},
            {"slug": "--option"}, {}, None, {"slug": "custom-1"},
        ]}))
        self.assertEqual(catalog(self.home)["codex"], {
            "source": "local", "required": False, "models": ["custom-1"],
        })
        validate_model("codex", "custom-1", self.home)
        for name in ("--option", "internal", "unknown", "gpt-6.2-sol"):
            with self.assertRaises(ValueError):
                validate_model("codex", name, self.home)

    def test_invalid_cache_offers_named_fallbacks_and_preserves_host_requirements(self):
        (self.home / ".codex").mkdir()
        (self.home / ".codex/models_cache.json").write_text("{")
        data = catalog(self.home)
        for host, model in (("codex", "gpt-6.2-sol"), ("claude", "sonnet"),
                            ("opencode", "opencode/mimo-v2.6-flash-free"),
                            ("agy", "gemini-4-neon-low")):
            self.assertEqual(data[host]["source"], "fallback")
            self.assertIn(model, data[host]["models"])
            validate_model(host, model, self.home)
            if host in ("agy", "opencode"):
                self.assertTrue(data[host]["required"])
                with self.assertRaises(ValueError):
                    validate_model(host, None, self.home)
            else:
                self.assertFalse(data[host]["required"])
                validate_model(host, None, self.home)
        with self.assertRaises(ValueError):
            validate_model(None, "anything", self.home)

    def test_refresh_only_runs_fixed_list_commands_and_keeps_results_by_home(self):
        hosts = self.home / "bin"
        hosts.mkdir()
        for host in ("agy", "opencode"):
            cli = hosts / host
            cli.write_text("""#!/usr/bin/python3
import os, sys
assert sys.argv[1:] == ['models']
assert 'TEST_SECRET' not in os.environ
assert not os.listdir('.') and not sys.stdin.read()
print('gemini-future\\tFuture')
print('opencode/test-free')
print('opencode/test-paid')
print('--bad-option')
""")
            cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(hosts), TEST_SECRET="sentinel"):
            self.assertEqual(catalog(self.home)["agy"]["source"], "fallback")
            data = catalog(self.home, refresh=True)
        self.assertEqual(data["agy"]["models"], ["gemini-future"])
        self.assertEqual(data["opencode"]["models"], ["opencode/test-free"])
        self.assertEqual(data["opencode"]["source"], "local")
        validate_model("agy", "gemini-future", self.home)
        with self.assertRaises(ValueError):
            validate_model("agy", "gemini-future", self.home / "other")
        cache = self.home / ".cache/agentc/models.json"
        self.assertEqual(json.loads(cache.read_text()), {
            "agy": ["gemini-future"], "opencode": ["opencode/test-free"],
        })
        self.assertEqual(cache.stat().st_mode & 0o077, 0)
        # Fresh CLI with no installed tools must recognize the Studio selection.
        script = Path(__file__).resolve().parents[1] / "agentc"
        subprocess.run(
            [script, "--project", self.home, "--agent", "agy:gemini-future", "--save"],
            check=True, stdout=subprocess.DEVNULL, env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"},
        )
        with patch.dict(os.environ, PATH="/missing"):
            stale = catalog(self.home, refresh=True)
        for host in ("agy", "opencode"):
            self.assertEqual(stale[host], dict(data[host], source="stale"))
        self.assertEqual(catalog(self.home), stale)
        self.assertEqual(json.loads(cache.read_text())["stale"], ["agy", "opencode"])
        # Successful refresh clears the marker only for the host that recovered.
        (hosts / "agy").write_text("#!/bin/sh\nexit 0\n")
        with patch.dict(os.environ, PATH=str(hosts)):
            refreshed = catalog(self.home, refresh=True)
        self.assertEqual(refreshed["agy"], stale["agy"])
        self.assertEqual(refreshed["opencode"], data["opencode"])
        self.assertEqual(catalog(self.home), refreshed)

    def test_linked_cache_is_ignored_and_nonzero_listings_are_discarded(self):
        other = self.home / "other"
        other.mkdir()
        (self.home / ".cache").symlink_to(other)
        hosts = self.home / "bin"
        hosts.mkdir()
        cli = hosts / "agy"
        cli.write_text("#!/bin/sh\necho gemini-browser\n")
        cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(hosts)):
            catalog(self.home, refresh=True)
            validate_model("agy", "gemini-browser", self.home)
            cli.write_text("#!/bin/sh\necho gemini-failed\nexit 1\n")
            data = catalog(self.home, refresh=True)
            self.assertEqual(data["agy"]["source"], "stale")
            self.assertEqual(data["agy"]["models"], ["gemini-browser"])
            self.assertEqual(data["opencode"]["source"], "fallback")
            self.assertEqual(list(other.iterdir()), [])
