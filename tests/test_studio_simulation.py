import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import studio_simulation as simulation


class Simulation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "project"
        self.root.mkdir()

    def plan(self, nodes, edges=(), budget=1000, **options):
        return simulation.preview(
            self.root,
            self.home,
            {
                "studio": {
                    "workflow": {
                        "nodes": nodes,
                        "edges": list(edges),
                        "budget": budget,
                        "parallel": 3,
                        **options,
                    }
                }
            },
        )

    def test_budget_and_write_conflicts_before_dispatch(self):
        tasks = [
            {
                "id": key,
                "kind": "agent",
                "tokens": 300,
                "host": "codex",
                "prompt": "Edit tests",
                "paths": [path],
            }
            for key, path in (("a", "lib"), ("b", "lib/a.py"), ("c", "lib2"))
        ]
        draft = self.plan(tasks)
        self.assertEqual(draft["estimate"], 900)
        self.assertEqual(
            draft["conflicts"], [{"source": "a", "target": "b", "paths": ["lib/a.py"]}]
        )
        self.assertTrue(draft["blockers"])
        ordered = self.plan(tasks, [{"source": "a", "target": "b"}])
        self.assertFalse(ordered["blockers"])
        self.assertEqual(ordered["waves"], [["a", "c"], ["b"]])
        self.assertIn(
            "budget", " ".join(self.plan(tasks, budget=800)["blockers"]).lower()
        )
        self.assertFalse(list(self.root.iterdir()))

    def test_revision_tracks_behavior_but_not_canvas_positions(self):
        node = {"id": "step", "kind": "code", "language": "python", "code": "output=42"}
        original = self.plan([node])
        self.assertEqual(
            original["simulation"], self.plan([dict(node, x=24, y=99)])["simulation"]
        )
        self.assertNotEqual(
            original["simulation"],
            self.plan([dict(node, code="output=45")])["simulation"],
        )
        self.assertTrue(
            self.plan([{"kind": "mcp", "id": "m", "connector": "unregistered"}])[
                "blockers"
            ]
        )

    def test_custom_workflow_nested_denials_cannot_be_lost(self):
        graph = {
            "nodes": [
                {
                    "id": "read",
                    "kind": "cli",
                    "connector": "local",
                    "permissions": {"cli": "auto"},
                }
            ],
            "edges": [],
        }
        result = self.plan(
            [
                {
                    "kind": "group",
                    "graph": graph,
                    "id": "outer",
                    "permissions": {"cli": "deny"},
                }
            ]
        )
        self.assertEqual(result["graph"]["nodes"][0]["permissions"]["cli"], "deny")

    def test_inherited_budget_limits_execution(self):
        doc = {
            "studio": {
                "template": {
                    "name": "basic",
                    "version": 1,
                    "settings": {"routing": {"tokens": 150}},
                },
                "workflow": {"nodes": [{"kind": "approval", "id": "review"}]},
            }
        }
        self.assertEqual(simulation.preview(self.root, self.home, doc)["budget"], 150)
        doc["studio"]["workflow"]["budget"] = 151
        with self.assertRaisesRegex(ValueError, "ceiling"):
            simulation.preview(self.root, self.home, doc)
