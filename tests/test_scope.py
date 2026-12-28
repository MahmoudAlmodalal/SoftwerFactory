import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from planning import impact, schedule


class Scope(unittest.TestCase):
    def test_identity(self):
        a = {"name": "shop", "features": ["book", "pay"]}
        first = schedule(a)
        a["features"].reverse()
        second = schedule(a)
        self.assertEqual(
            {x["id"]: x["title"] for x in first["features"]},
            {x["id"]: x["title"] for x in second["features"]},
        )
        self.assertTrue(
            all(
                t["status"] == "draft" and not t["allowed_paths"]
                for t in first["tasks"]
            )
        )

    def test_impact(self):
        f = [
            {"title": n, "id": n, "depends": deps}
            for n, deps in [("a", []), ("b", ["a"]), ("c", [])]
        ]
        before = {"name": "a", "features": f}
        after = dict(before, features=[dict(f[0], acceptance="ok"), *f[1:]])
        self.assertEqual(impact(before, after)["affected"], ["a", "b"])
        self.assertEqual(impact(before, after)["preserved"], ["c"])

    def test_paths(self):
        with self.assertRaises(ValueError):
            schedule(
                {
                    "name": "a",
                    "features": [{"title": "x", "allowed_paths": ["../outside"]}],
                }
            )

    def test_defer(self):
        b = schedule(
            {
                "name": "booking",
                "features": [{"title": "export", "deferred": True}, "pay"],
            }
        )
        self.assertEqual(len(b["tasks"]), 3)
        self.assertEqual(b["deferred"][0]["title"], "export")

    def test_public_impact_preview_and_repair_budget(self):
        import json
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            def call(option, answers):
                return json.loads(subprocess.check_output(
                    [sys.executable, "skills/agentc/scripts/agentc.py", "--project",
                     tmp, option, "--input", "-"], input=json.dumps(answers).encode()
                ))

            features = [
                {"id": k, "title": k, "depends": deps, "acceptance": "ok"}
                for k, deps in (("book", []), ("cancel", ["book"]), ("notify", []))
            ]
            plan = call("--plan", {"name": "Booking", "diagrams": "none",
                                   "routing": {"tokens": 900}, "features": features})
            board = plan["phase2"]["backlog"]
            self.assertEqual(sum(board["budget"].values()), 900)
            self.assertEqual(board["budget"]["repairs"], 60)
            self.assertIn("views", board["tasks"][1]["blockers"])
            features[0]["acceptance"] = "unique"
            impact = call("--preview-plan", {"features": features[::-1]})["impact"]
            self.assertEqual(impact["affected"], ["book", "cancel"])
            self.assertEqual(impact["preserved"], ["notify"])
            self.assertEqual(len(list(Path(tmp).glob(".agentc/discovery/revision-*"))), 1)
