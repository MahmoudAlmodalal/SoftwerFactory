"""Studio works through the same draft protocol for both hosts."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class StudioWorkflow(unittest.TestCase):
    def test_workspace_routes_board_and_approval_requests(self):
        import sys

        sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
        from studio_api import Workspace

        workspace = Workspace(self.root, self.home)
        permissions = workspace.request("permission.status", {})
        self.assertEqual(permissions["pending"], [])
        with self.assertRaises(ValueError):
            workspace.request(
                "save",
                {
                    "doc": {"studio": {"permissions": {"agent": "unsafe"}}},
                    "etag": workspace.state()["etag"],
                },
            )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "project"
        self.root.mkdir()

    def cli(self, *args, patch=None):
        return json.loads(
            subprocess.check_output(
                [ROOT / "agentc", *args, "--project", self.root],
                input=json.dumps(patch),
                text=True,
                env={**os.environ, "HOME": str(self.home)},
            )
        )

    def test_shared_draft_keeps_project_state_out_of_template(self):
        doc = {
            "studio": {
                "workflow": {
                    "nodes": [{"id": "start", "kind": "approval"}],
                    "edges": [],
                },
                "permissions": {"github": "deny"},
                "agents": {},
                "elements": {},
                "checks": [],
            }
        }
        current = self.cli("config", "status")
        updated = self.cli(
            "config", "draft", "--etag", current["etag"], "--input", "-", patch=doc
        )
        self.assertEqual(updated["doc"], doc)
        self.assertFalse((self.root / ".agentc/discovery/answers.json").exists())
        self.cli("templates", "publish", "--name", "demo", "--etag", updated["etag"])
        template = self.cli("templates", "template", "--name", "demo")
        self.assertNotIn("permissions", template["settings"])
        self.assertNotIn("workflow", template["settings"])
        self.assertNotIn("studio", self.cli("config", "preview")["answers"])
