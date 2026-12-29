"""Guided Studio preflight against isolated projects, without launching a host."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))

import studio_guided
from studio_api import Workspace, Conflict
from policy import project_vault
from test_subscription_runner import install_hosts


class Guided(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.root = self.home / "project"
        self.root.mkdir()
        (self.root / "src").mkdir()
        (self.root / "src/a.py").write_text("pass")
        self.node = dict(id="demo", kind="agent", host="codex", prompt="Fix bug",
                         paths=["src/a.py"], tokens=200)
        self.doc = {"studio": {"workflow": {"budget": 200, "nodes": [self.node]}}}
        env = patch.dict(os.environ, HOME=str(self.home), PATH=f"{self.home}:/usr/bin:/bin",
                         clear=True)
        env.start()
        self.addCleanup(env.stop)

    def request(self, action="check", **data):
        return studio_guided.request(self.root, self.home, "guided." + action,
                                     {"doc": self.doc, **data})

    def test_browse_is_shallow_and_does_not_offer_sensitive_paths_or_links(self):
        for name in [".env", "key.pem", "customer.credentials.json", ".git", "build",
                     "secrets", "node_modules", "private.key", "terms.txt.bak"]:
            (self.root / name).touch()
        (self.root / "outside").symlink_to(self.home)
        (self.root / "src/alias").symlink_to(self.root / "src/a.py")
        self.assertEqual(self.request("files"), {
            "entries": [{"path": "src", "directory": True}], "truncated": False,
        })
        self.assertEqual(self.request("files", directory="src")["entries"],
                         [{"path": "src/a.py", "directory": False}])
        for directory in ("..", "/etc", "./src", "outside", ".git", "src/alias"):
            with self.subTest(directory=directory), self.assertRaises(ValueError):
                self.request("files", directory=directory)

    def test_invalid_selections_report_each_problem_without_creating_a_vault(self):
        self.node.update(paths=["../private"], tokens=0, model="invented")
        result = self.request()
        self.assertFalse(result["ready"])
        self.assertTrue({"files_invalid", "budget_missing", "model_unlisted", "git_required"}
                        <= {r["reason"] for r in result["checks"]})
        self.assertFalse((self.home / ".config").exists())

    def test_only_pinned_operator_settings_can_satisfy_local_checks(self):
        for args in (["init", "-q"], ["add", "src"],
                     ["-c", "user.name=Demo", "-c", "user.email=d@localhost",
                      "commit", "-qm", "Demo"]):
            subprocess.run(["git", *args], cwd=self.root, check=True)
        self.assertIn("coordinator_missing", {r["reason"] for r in self.request()["checks"]})
        host = install_hosts(self.home, ("codex",))["codex"]
        vault = project_vault(self.home / ".config/agentc/coordinator", self.root)
        vault.parent.mkdir(mode=0o700, parents=True)
        vault.mkdir(mode=0o700)
        path = vault / "hosts.json"
        path.write_text(json.dumps({
            "hosts": {"codex": asdict(host)},
            "guard": {"executable": host.binary, "sha256": host.sha256},
        }, default=str))
        path.chmod(0o600)
        result = self.request()
        self.assertTrue(result["ready"], result)
        self.assertTrue(result["simulation"] and result["head"])
        rows = {row["key"]: row["status"] for row in result["checks"]}
        self.assertEqual(rows["authorization"], "pending")
        self.assertEqual(rows["login"], "unknown")
        self.assertEqual(list(vault.iterdir()), [path])
        self.assertNotIn(str(self.home), json.dumps(result))
        host.binary.write_text("pin changed")
        self.assertIn("guard_invalid", {r["reason"] for r in self.request()["checks"]})

    def test_start_rechecks_the_saved_scope_and_never_trusts_client_readiness(self):
        workspace = Workspace(self.root, self.home)
        state = workspace.request("save", {"doc":self.doc, "etag":workspace.state()["etag"]})
        with patch("studio_run.request") as dispatch:
            with self.assertRaises(Conflict):
                workspace.request("guided.start", {"etag":"obsolete"})
            with self.assertRaisesRegex(ValueError, "fresh readiness"):
                workspace.request("guided.start", {
                    "doc":{}, "etag":state["etag"], "simulation":"forged", "ready":True,
                })
            draft = workspace.request("draft", {"etag":state["etag"], "doc":self.doc})
            with self.assertRaisesRegex(ValueError, "Save and recheck"):
                workspace.request("guided.start", {"etag":draft["etag"]})
            dispatch.assert_not_called()
