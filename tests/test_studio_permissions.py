import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from studio_permissions import authorize, request


class ExecutionPermissions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "repo"
        self.root.mkdir()

    def check(self, **params):
        args = {"operation": "agent", "target": "reviewer", "revision": "a", "run": "1"}
        return authorize(self.root, self.home, **{**args, **params})

    def action(self, action="status", **data):
        return request(self.root, self.home, "permission." + action, data)

    def test_nested_github_write_cannot_bypass_any_deny(self):
        effects = [
            {
                "operation": "cli",
                "target": "publish",
                "effects": [{"operation": "github.push", "target": "main"}],
            }
        ]
        for scope in ("agent", "stage", "element", "project"):
            with self.subTest(scope=scope):
                result = self.check(
                    effects=effects,
                    **{scope: {"github": "deny", "github.push": "auto"}}
                )
                self.assertFalse(result["allowed"])
                self.assertEqual(result["reason"], "denied")

    def test_concurrent_retries_consume_once_even_for_untrusted_auto(self):
        args = {"project": {"agent": "auto"}, "stage": {"*": "each"}}
        decision = self.check(**args)
        self.assertEqual(decision["reason"], "pending")
        self.assertEqual(decision["mode"], "each")
        self.assertEqual(self.action()["pending"][0]["target"], "reviewer")
        with self.assertRaises(ValueError):
            self.action("approve", id=decision["id"], duration="persistent")
        self.action("approve", id=decision["id"], duration="once")
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: self.check(**args), range(6)))
        self.assertEqual(sum(row["allowed"] for row in responses), 1)
        self.assertIn("consumed", [row["event"] for row in self.action()["audit"]])

    def test_grant_scope_expiry_and_revocation(self):
        args = {"effects": [{"operation": "api", "target": "staging"}]}
        for duration in ("run", "ttl", "persistent"):
            with self.subTest(duration=duration):
                pending = self.check(**args)
                self.assertFalse(pending["allowed"])
                self.action("approve", id=pending["id"], duration=duration, seconds=60)
                self.assertTrue(self.check(**args)["allowed"])
                self.assertFalse(self.check(target="other", **args)["allowed"])
                self.assertFalse(self.check(revision="b", **args)["allowed"])
                self.assertFalse(self.check()["allowed"])
                self.assertEqual(
                    self.check(run="2", **args)["allowed"], duration != "run"
                )
                if duration == "ttl":
                    import time

                    with patch("time.time", return_value=time.time() + 65):
                        self.assertFalse(self.check(**args)["allowed"])
                        self.assertIn(
                            "expired", [row["event"] for row in self.action()["audit"]]
                        )
                else:
                    self.action("revoke", id=pending["id"])
                    self.assertFalse(self.check(**args)["allowed"])

    def test_only_owner_can_relax_global_default(self):
        self.assertFalse(self.check(project={"*": "auto"})["allowed"])
        self.action("policy", rules={"agent": "auto", "cli": "deny"})
        self.assertTrue(self.check()["allowed"])
        self.assertEqual(
            self.check(effects=[{"operation": "cli", "target": "test"}])["reason"],
            "denied",
        )
        self.assertEqual(self.check(stage={"agent": "each"})["mode"], "each")
        self.assertFalse(self.check(agent={"agent": "first"})["allowed"])
        pending = self.check(effects=[{"operation": "api", "target": "staging"}])
        self.action("deny", id=pending["id"])
        self.assertEqual(
            self.check(effects=[{"operation": "api", "target": "staging"}])["reason"],
            "denied",
        )
        self.action("revoke", id=pending["id"])
        self.assertEqual(
            self.check(effects=[{"operation": "api", "target": "staging"}])["reason"],
            "pending",
        )
        with self.assertRaises(ValueError):
            self.check(stage={"agent": "always"})

    def test_store_is_private_external_and_unlinked(self):
        with self.assertRaises(ValueError):
            request(self.root, self.root, "permission.status", {})
        (self.home / ".agentc-permissions").symlink_to(
            self.root, target_is_directory=True
        )
        with self.assertRaises(ValueError):
            self.action("policy", rules={"*": "auto"})
        self.assertFalse(list(self.root.iterdir()))
        (self.home / ".agentc-permissions").unlink()
        self.action()
        db = self.home / ".agentc-permissions/studio.db"
        db.unlink()
        db.symlink_to(self.root / "policy.db")
        with self.assertRaises(ValueError):
            self.check()

    def test_denials_survive_less_restrictive_project_rules(self):
        self.action("policy", rules={"agent": "auto"})
        pending = self.check(project={"agent": "each"})
        self.action("deny", id=pending["id"])
        self.assertEqual(self.check(project={})["reason"], "denied")
        self.assertTrue(self.check(run="2")["allowed"])

    def test_audit_correlates_decision_without_target_or_run_text(self):
        pending = self.check()
        self.action("approve", id=pending["id"], duration="persistent")
        self.assertTrue(self.check()["allowed"])
        audit = self.action()["audit"]
        self.assertEqual(
            [row["event"] for row in audit], ["used", "approved", "requested"]
        )
        self.assertEqual(audit[0]["duration"], "persistent")
        self.assertEqual(audit[1]["id"], pending["id"])
        self.assertNotIn("reviewer", str(audit))
        self.assertNotIn("run", audit[1])
        other = self.home / "second-project"
        other.mkdir()
        self.assertEqual(
            request(other, self.home, "permission.status", {})["active"], []
        )
        self.assertEqual(
            request(other, self.home, "permission.status", {})["audit"], []
        )
