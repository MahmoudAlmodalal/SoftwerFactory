import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import agentc
import managers
import planning
import resolver


class PhaseTwo(unittest.TestCase):
    def test_task_budget(self):
        board = planning.schedule(self.a)
        with patch("managers.shutil.which", return_value=True):
            team = managers.team(self.plan, {"scores": {"claude": 92}, "tokens": 1000})
        managers.assign({"team": team, "backlog": board})
        self.assertEqual(sum(t["token_ceiling"] for t in board["tasks"]), 1000)
        self.assertEqual(board["tasks"][1]["tool"], "claude")
        self.assertNotEqual(board["tasks"][2]["tool"], "claude")

    def test_baseline_comparison(self):
        report = json.loads((ROOT / "examples/evaluation.json").read_text())
        self.assertEqual(resolver.evaluate(report)["recommendation"], "example")
        report["variants"]["example"].pop("case1")
        with self.assertRaises(ValueError):
            resolver.evaluate(report)

    def test_approved_alternative(self):
        self.authorize()
        self.plan["proposals"][0], self.plan["alternatives"][0] = (
            self.plan["alternatives"][0],
            self.plan["proposals"][0],
        )
        resolution = resolver.resolve(self.plan, self.root, self.home)
        self.assertEqual(resolution["matches"][0]["id"], "grilling")
        self.assertEqual(resolution["matches"][0]["status"], "eligible")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.skill = self.home / ".agents/skills/grilling"
        self.skill.mkdir(parents=True)
        (self.skill / "SKILL.md").write_text(
            "---\nname: grilling\ndescription: test\n---\nInterview"
        )
        self.policy = self.home / ".config/agentc/approvals.json"
        self.policy.parent.mkdir(parents=True)
        self.a = {"name": "Example", "goal": "Book", "diagrams": "none"}
        self.plan = agentc.preview(self.a)

    def authorize(self, risk="medium", approved=True):
        match = resolver.resolve(self.plan, self.root, self.home)["matches"][0]
        rule = {
            **match,
            "source": "local-test",
            "commit": "a" * 40,
            "license": "MIT",
            "risk": risk,
            "approved": approved,
            "tested": True,
            "private": "hidden",
        }
        self.policy.write_text(json.dumps({"grilling": rule}))

    def install(self, *names):
        return resolver.install(
            self.plan, self.root, self.home, list(names or ["grilling"])
        )

    def test_install_pinned_and_idempotent(self):
        self.authorize()
        self.install()
        self.install()
        lock = (self.root / ".agentc/skills.lock").read_text()
        self.assertNotIn("hidden", lock)
        alias = self.root / ".claude/skills/grilling"
        self.assertEqual(alias.resolve(), self.root / ".agents/skills/grilling")
        (alias / "SKILL.md").write_text("different")
        with self.assertRaises(ValueError):
            self.install()

    def test_reject_unapproved_and_changed(self):
        with self.assertRaises(ValueError):
            self.install()
        self.authorize("high", False)
        with self.assertRaises(ValueError):
            self.install()
        self.authorize()
        (self.skill / "ref.md").write_text("new file")
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse((self.root / ".agents").exists())

    def test_batch_and_boundary(self):
        self.authorize()
        with self.assertRaises(ValueError):
            self.install("grilling", "../other")
        self.assertFalse((self.root / ".agents").exists())
        (self.root / ".claude").symlink_to(self.home)
        with self.assertRaises(ValueError):
            self.install()

    def test_automatic_low_risk_and_search(self):
        self.authorize("low", False)
        self.assertIn("grilling", resolver.search("grill", self.home)["local"])
        self.assertEqual(self.install(), ["grilling"])

    def test_tool_routing(self):
        with patch(
            "managers.shutil.which", side_effect=lambda n: n in ("codex", "claude")
        ):
            team = managers.team(
                self.plan, {"assign": {"Developer": "claude"}, "tokens": 100}
            )
            roles = {r["role"]: r for r in team["roles"]}
            self.assertEqual(roles["Reviewer"]["tool"], "codex")
            self.assertEqual(roles["Reviewer"]["session"], "independent")
            with self.assertRaises(ValueError):
                managers.team(
                    self.plan, {"allowed": ["codex"], "assign": {"Developer": "claude"}}
                )

    def test_mcp_redaction_and_probe(self):
        script = self.home / "dummy.py"
        script.write_text(
            'import json,sys\nfor line in sys.stdin:\n m=json.loads(line)\n if "id" in m:\n  print(json.dumps({"id":m["id"],"result":{"protocolVersion":"2025-06-18"} if m["method"]=="initialize" else {"tools":[{"name":"sample"}]}}),flush=True)\n'
        )
        (self.home / ".claude.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "playwright": {
                            "command": sys.executable,
                            "args": [str(script)],
                            "env": {"TOKEN": "hidden"},
                        }
                    }
                }
            )
        )
        data = managers.integrations(
            agentc.preview(dict(self.a, platforms="web")), self.home
        )
        self.assertNotIn("hidden", json.dumps(data))
        self.assertFalse(data["servers"][0]["connected"])
        self.assertEqual(
            managers.probe("playwright", self.root, self.home)["tool_count"], 1
        )
        with self.assertRaises(ValueError):
            managers.probe("fake", self.root, self.home)

    def test_schedule(self):
        a = dict(
            self.a,
            features=[
                {"id": "b", "title": "Second", "depends": ["a"]},
                {"id": "a", "title": "First"},
            ],
        )
        board = planning.schedule(a)
        self.assertEqual(board["tasks"][3]["depends"], ["a-review"])
        self.assertEqual(board["features"][1]["wave"], 2)
        a["features"][1]["depends"] = ["b"]
        with self.assertRaises(ValueError):
            planning.schedule(a)

    def test_review(self):
        a = dict(self.a, services=["email"], hosts=[["A", "http", "B"]])
        board = planning.schedule(a)
        rules = lambda: {i["id"] for i in planning.review(agentc.preview(a), board)}
        self.assertTrue({"external-failure", "rollback"} <= rules())
        a.update(failure="retry", rollback="restore")
        self.assertFalse({"external-failure", "rollback"} & rules())

    def test_feedback_revision_and_source(self):
        (self.root / "diagrams").mkdir()
        src = self.root / "diagrams/context.mmd"
        src.write_text("graph")
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        manifest = self.root / "review-manifest.json"
        manifest.write_text(
            json.dumps({"revision": "a", "hashes": {"context": digest}})
        )
        f = self.root / "feedback.json"
        row = {"id": "context", "hash": digest, "note": "edit", "status": "change"}
        f.write_text(json.dumps({"revision": "b", "report": [row]}))
        with self.assertRaises(ValueError):
            planning.feedback(f, self.root)
        f.write_text(json.dumps({"revision": "a", "report": [row]}))
        self.assertEqual(planning.feedback(f, self.root), [row])
        src.write_text("changed")
        with self.assertRaises(ValueError):
            planning.feedback(f, self.root)

    def test_package(self):
        answers = self.home / "answers.json"
        answers.write_text(json.dumps(self.a))
        with (
            patch.object(Path, "home", return_value=self.home),
            patch.object(
                sys,
                "argv",
                [
                    "agentc",
                    "--project",
                    str(self.root),
                    "--input",
                    str(answers),
                    "--plan",
                ],
            ),
            patch("builtins.print"),
        ):
            agentc.main()
        state = self.root / ".agentc/discovery"
        revision = state / (state / "last-revision").read_text()
        for name in (
            "PRD.md",
            "roadmap.md",
            "team.md",
            "architecture-review.md",
            "phase2.json",
            "tasks.json",
        ):
            self.assertTrue((revision / name).is_file())
        self.assertFalse((self.root / ".agents").exists())
