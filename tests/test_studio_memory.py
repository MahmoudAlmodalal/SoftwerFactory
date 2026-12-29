import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from studio_api import Workspace
from studio_run import _route
from studio_simulation import preview


class Memory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.doc = {
            "studio": {
                "agents": {
                    key: {
                        "host": "codex",
                        "prompt": "Test",
                        "paths": ["x"],
                        "tokens": 50,
                    }
                    for key in ["amy", "bo"]
                },
                "workflow": {
                    "budget": 100,
                    "nodes": [
                        {
                            "id": "step",
                            "kind": "agent",
                            "agent": "amy",
                            "attempts": 2,
                            "fallback": ["bo"],
                        }
                    ],
                    "edges": [],
                },
                "memory": {
                    "summary": "Example",
                    "decisions": [
                        {"id": "change", "text": "Private context", "targets": ["amy"]}
                    ],
                },
            }
        }

    def test_preview_only_delivers_decisions_to_explicit_recipients(self):
        result = preview(self.root, self.home, self.doc)
        node = result["graph"]["nodes"][0]
        self.assertIn("Private context", node["prompt"])
        self.assertNotIn("Private context", _route(node, 2)["prompt"])
        self.assertNotIn(
            "Private context", self.doc["studio"]["agents"]["amy"]["prompt"]
        )
        self.doc["studio"]["memory"]["decisions"][0]["text"] = "Updated context"
        self.assertNotEqual(
            result["simulation"], preview(self.root, self.home, self.doc)["simulation"]
        )

    def test_decisions_cannot_be_saved_without_recipients(self):
        workspace = Workspace(self.root, self.home)
        self.doc["studio"]["memory"]["decisions"][0]["targets"] = []
        with self.assertRaisesRegex(ValueError, "recipient"):
            workspace.request(
                "save", {"doc": self.doc, "etag": workspace.state()["etag"]}
            )
