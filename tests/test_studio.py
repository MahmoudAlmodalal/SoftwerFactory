import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
from studio_api import Conflict, Workspace, server


class Studio(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.root = self.home / "agentc"
        self.root.mkdir()
        (self.root / "README.md").write_text("# AgentC")
        self.w = Workspace(self.root, self.home)

    def write(self, action, **data):
        return self.w.request(action, {"etag": self.w.state()["etag"], **data})

    def project(self):
        return {
            "mode": "feature",
            "goal": "Compare two plans",
            "name": "AgentC",
            "diagrams": "none",
            "studio": {"template": self.w.template("python-project")},
            "x_cli": "yes",
            "x_compat": "Preserve --preview-plan",
            "routing": {"tokens": 9000},
        }

    def cli(self, *args, data=None, ok=True):
        run = subprocess.run(
            [ROOT / "agentc", *args, "--project", self.root],
            check=False,
            text=True,
            input=json.dumps(data),
            capture_output=True,
            env={**os.environ, "HOME": str(self.home)},
        )
        if ok:
            self.assertEqual(run.returncode, 0, run.stderr)
            return json.loads(run.stdout)
        self.assertNotEqual(run.returncode, 0)
        return run.stderr

    def test_unknown_model_is_editable_but_cannot_be_assigned_or_saved(self):
        doc = self.project()
        doc["routing"].update(allowed=["codex"], models={"codex": "nonexistent"})
        with patch("shutil.which", return_value="/fixture/codex"):
            plan = self.w.request("preview", {"doc": doc})
        self.assertEqual(plan["phase2"]["team"]["ranked"], [])
        with self.assertRaisesRegex(ValueError, "codex"):
            self.write("save", doc=doc)
        self.assertFalse(self.w.state()["saved"])
        self.cli("--input", "-", "--save", data=doc, ok=False)

    def test_overrides_and_workflow_nodes_check_the_effective_host(self):
        doc = self.project()
        doc["studio"]["agents"] = {"dev": {"host": "codex"}}
        node = {"kind": "agent", "agent": "dev", "model": "nonexistent"}
        for patch in ({"agentOverrides": {"dev": {"model": "nonexistent"}}},
                      {"workflow": {"nodes": [{"kind": "group", "graph": {"nodes": [node]}}]}}):
            with self.subTest(patch=patch), self.assertRaisesRegex(ValueError, "codex"):
                self.write("save", doc=dict(doc, studio={**doc["studio"], **patch}))

    def test_switching_hosts_requires_a_model_on_overrides_and_nested_stages(self):
        doc = self.project()
        studio = doc["studio"]
        studio["agents"] = {"dev": {"host": "claude", "model": "sonnet"}}
        stage = {"kind": "review", "agent": "dev", "host": "opencode"}
        group = {"kind": "group", "graph": {"nodes": [stage]}}
        for settings in (
            {"agentOverrides": {"dev": {"host": "agy"}}},
            {"workflow": {"nodes": [{"kind": "group", "graph": {"nodes": [group]}}]}},
        ):
            with self.subTest(settings=settings), self.assertRaisesRegex(ValueError, "model"):
                self.write("save", doc=dict(doc, studio={**studio, **settings}))
        self.assertFalse(self.w.state()["saved"])
        studio["agentOverrides"] = {"dev": {"host": "agy", "model": "gemini-4-neon-low"}}
        stage["host"] = "agy"
        studio["workflow"] = {"nodes": [group]}
        self.write("save", doc=doc)
        self.assertEqual(self.w.state()["saved"]["studio"], studio)

    def test_refresh_lists_models_without_mutating_draft(self):
        self.write("draft", doc=self.project())
        before = self.w.state()
        with patch.dict(os.environ, PATH=""):
            catalog = self.w.request("models.refresh", {})
        self.assertEqual(self.w.request("state", {})["meta"]["modelCatalog"], catalog)
        self.assertTrue(catalog["agy"]["required"])
        self.assertFalse(catalog["codex"]["required"])
        self.assertEqual(self.w.state(), before)

    def test_disabled_model_can_be_saved_without_joining_the_team(self):
        doc = self.project()
        doc["routing"].update(allowed=["codex"], inactive_models={"agy": "gemini-4-neon-low"})
        self.write("save", doc=doc)
        self.assertEqual(self.w.state()["saved"]["routing"], doc["routing"])
        self.assertNotIn("agy", self.w.plan(doc)["phase2"]["team"]["models"])
        doc["routing"]["inactive_models"]["agy"] = "--unsafe"
        with self.assertRaises(ValueError):
            self.write("draft", doc=doc)

    def test_cli_and_dashboard_share_a_draft_and_generation(self):
        original = self.cli("config", "state")
        doc = self.project()
        p = self.cli("config", "preview", "--input", "-", data=doc)
        self.assertFalse((self.root / ".agentc").exists())
        self.assertEqual(len(p["phase2"]["backlog"]["tasks"]), 9)
        self.assertEqual(
            [m["id"] for m in p["studio"]["matches"]], ["cli-docs", "cli-tests"]
        )
        self.assertIn("preserve", p["questions"])
        self.cli(
            "config", "draft", "--etag", original["etag"], "--input", "-", data=doc
        )
        self.assertEqual(self.w.state()["doc"], doc)
        self.assertFalse(self.w.answers.exists())
        with self.assertRaises(ValueError):
            self.write("generate")
        self.write("save")
        plan = self.write("generate")
        self.assertTrue((Path(plan["revision"]) / "PRD.md").exists())
        again = self.cli("--preview-plan")
        self.assertEqual(again["phase2"]["backlog"], p["phase2"]["backlog"])
        self.assertEqual(again["impact"]["affected"], [])
        self.assertNotIn("features", json.loads(self.w.answers.read_text()))
        updated = self.cli(
            "config", "preview", "--input", "-", data={"x_compat": "Different scope"}
        )
        self.assertIn("cli-tests", updated["impact"]["affected"])

    def test_hidden_questions_manual_override_and_priority(self):
        doc = self.project()
        doc["features"] = [{"id": "cli-tests", "title": "Manual test"}]
        p = self.w.plan(doc)
        self.assertEqual(p["studio"]["manual"], ["cli-tests"])
        self.assertEqual(p["answers"]["features"][0]["title"], "Manual test")
        doc["x_cli"] = "no"
        p = self.w.plan(doc)
        self.assertNotIn("x_compat", p["answers"])
        self.assertIn("x_compat", doc)
        self.assertFalse(p["studio"]["matches"])
        self.assertEqual(p["answers"]["features"], doc["features"])
        doc["mode"] = "review"
        doc["x_cli"] = "yes"
        self.assertFalse(self.w.plan(doc)["studio"]["matches"])

    def test_conflicts_and_restore(self):
        before = self.w.state()
        first = self.write("save", doc=self.project())
        with self.assertRaises(Conflict):
            self.w.request("save", before)
        self.w.request(
            "draft", {"etag": first["etag"], "patch": {"goal": "Studio draft"}}
        )
        self.cli("--input", "-", "--save", data={"goal": "CLI update"})
        self.assertTrue(self.w.state()["stale"])
        with self.assertRaises(Conflict):
            self.write("save")
        self.write("save", resolve=True)
        history = self.w.request("state", {})["history"]
        restored = self.write("restore", id=history[0])
        self.assertEqual(restored["doc"]["goal"], "CLI update")
        self.assertEqual(restored["saved"]["goal"], "Studio draft")
        self.assertEqual(self.write("discard")["doc"]["goal"], "Studio draft")

    def test_templates_pinned_and_project_overrides_win(self):
        self.write("publish", name="sample", doc=self.project())
        self.write("apply", name="sample", patch={"routing": {"tokens": 1200}})
        self.write("save")
        second = self.project()
        second["studio"]["rules"] = {"extra": {"skill": "tdd"}}
        self.write("publish", name="sample", doc=second)
        self.assertEqual(self.w.state()["doc"]["studio"]["template"]["version"], 1)
        self.assertNotIn("goal", self.w.template("sample")["settings"])
        update = self.write("apply", name="sample")
        self.assertEqual(update["doc"]["studio"]["template"]["version"], 2)
        self.assertEqual(
            self.w.plan(update["doc"])["answers"]["routing"]["tokens"], 1200
        )
        self.assertNotIn("extra", self.w.template("sample", 1)["settings"]["rules"])

    def test_invalid_configs_never_saved(self):
        for custom in (
            {"rules": {"bad": {"execute": "bad"}}},
            {"rules": {"bad": {"skill": "bogus"}}},
            {
                "questions": {
                    "x_a": {"ar": "A", "when": [{"field": "x_a", "op": "set"}]}
                }
            },
            {"questions": {"x_bad": {"en": "Name", "type": "choice"}}},
            {
                "questions": {
                    "name": {"ar": "Name", "when": [{"field": "absent", "op": "set"}]}
                }
            },
            {"routing": {"tokens": 0}},
            {"signals": {"web": "|"}},
        ):
            with self.subTest(custom=custom), self.assertRaises(ValueError):
                self.write("save", doc={"studio": custom})
        self.assertFalse(self.w.answers.exists())
        with self.assertRaises(ValueError):
            self.write("publish", name="../escape")
        self.w.store.parent.mkdir()
        self.w.store.symlink_to(self.home)
        with self.assertRaises(ValueError):
            self.w.request("state", {})

    def test_agent_fallback_is_a_proposal(self):
        doc = self.project()
        doc["routing"].update(
            allowed=["codex", "claude"], assign={"Developer": "claude"}
        )
        with patch("managers.shutil.which", side_effect=lambda name: name == "codex"):
            p = self.w.plan(doc)
        self.assertEqual(
            p["studio"]["fallbacks"],
            [{"role": "Developer", "requested": "claude", "suggested": "codex"}],
        )
        self.assertEqual(p["phase2"]["team"]["execution"], "proposal-only")
        self.assertEqual(p["activated"], [])

    def test_http_access(self):
        listener, url = server(self.w)
        thread = threading.Thread(target=listener.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(listener.server_close)
        self.addCleanup(listener.shutdown)
        addr, token = url.split("/#")
        headers = {
            "Origin": addr,
            "X-Studio": token,
            "Content-Type": "application/json",
        }
        for extra, expected in (
            ({}, 200),
            ({"Origin": "null"}, 403),
            ({"X-Studio": "bad"}, 403),
            ({"Host": "bad"}, 403),
        ):
            conn = http.client.HTTPConnection(*listener.server_address, timeout=4)
            try:
                conn.request(
                    "POST", "/api", json.dumps({"action": "state"}), headers | extra
                )
                response = conn.getresponse()
                self.assertEqual(response.status, expected)
                response.read()
            finally:
                conn.close()

    def test_installed_hosts_use_one_draft_without_node(self):
        env = {**os.environ, "HOME": str(self.home), "PATH": ""}
        subprocess.check_output(
            [
                sys.executable,
                ROOT / "setup_agentc.py",
                "--apply",
                "--project",
                self.root,
            ],
            env=env,
        )

        def helper(host, *args):
            installed = self.root / host / "skills/agentc"
            self.assertTrue((installed / "studio/src.js").is_file())
            return json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        installed / "scripts/agentc.py",
                        *args,
                        "--project",
                        self.root,
                    ],
                    env=env,
                    cwd=self.root,
                )
            )

        state = helper(".agents", "config", "state")
        helper(
            ".agents",
            "templates",
            "apply",
            "--name",
            "python-project",
            "--etag",
            state["etag"],
        )
        shared = helper(".claude", "config", "state")
        self.assertEqual(shared["doc"]["studio"]["template"]["version"], 1)
        self.assertFalse(self.w.answers.exists())
