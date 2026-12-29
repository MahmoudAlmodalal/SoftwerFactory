"""Exercise the same authenticated Studio boundary as two browser tabs."""

import http.client
import json
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from studio_api import Workspace, server
from studio_permissions import authorize


class ProjectsHTTP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.a = self.home / "client1" / "app"
        self.b = self.home / "client2" / "app"
        for root in (self.a, self.b):
            root.mkdir(parents=True)
        self.start(self.a)

    def start(self, root=None):
        with patch("pathlib.Path.home", return_value=self.home):
            listener, url = server(Workspace(root, self.home) if root else None)
        self.address = listener.server_address
        self.origin, self.token = url.split("/#")
        threading.Thread(
            target=listener.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        ).start()
        self.addCleanup(listener.server_close)
        self.addCleanup(listener.shutdown)

    def call(self, action, workspace=None, expected=200, **payload):
        conn = http.client.HTTPConnection(*self.address, timeout=10)
        if workspace is not None:
            payload["workspace"] = workspace
        try:
            conn.request(
                "POST",
                "/api",
                json.dumps(dict(payload, action=action)),
                {
                    "Origin": self.origin,
                    "X-Studio": self.token,
                    "Content-Type": "application/json",
                },
            )
            r = conn.getresponse()
            result = json.loads(r.read())
            self.assertEqual(r.status, expected, str(result)[:240])
            return result
        finally:
            conn.close()

    def test_two_tabs_identical_documents_and_late_writes(self):
        a = self.call("state")
        key = a["workspace"]
        other = self.call("projects.open", path=str(self.b))["workspace"]
        b = self.call("state", other)
        self.assertNotEqual(key, other)
        self.call("save", other, 409, etag=a["etag"], doc={"goal": "Wrong project"})
        self.call("save", expected=400, etag=a["etag"], doc={})
        self.call("state", "bad", 400)
        with ThreadPoolExecutor(2) as pool:
            results = [
                pool.submit(
                    self.call,
                    "draft",
                    s["workspace"],
                    etag=s["etag"],
                    doc={"goal": title},
                )
                for s, title in [(a, "alpha"), (b, "beta")]
            ]
            for result in results:
                result.result()
        self.assertEqual(self.call("state", key)["doc"], {"goal": "alpha"})
        self.assertEqual(self.call("state", other)["doc"], {"goal": "beta"})
        self.a.rename(self.home / "old")
        self.a.mkdir()
        self.call("state", key, 400)
        self.assertFalse((self.a / ".agentc").exists())

    def test_permissions_and_runs_do_not_follow_tabs(self):
        a = self.call("state")
        key = a["workspace"]
        other = self.call("projects.open", path=str(self.b))["workspace"]
        decision = authorize(
            self.a,
            self.home,
            operation="agent",
            target="reviewer",
            revision="a",
            run="1",
        )
        self.assertTrue(self.call("permission.status", key)["pending"])
        self.assertFalse(self.call("permission.status", other)["pending"])
        self.call("permission.approve", other, 400, id=decision["id"], duration="once")
        self.call("permission.approve", key, id=decision["id"], duration="once")
        doc = {
            "goal": "Wait for approval",
            "studio": {
                "workflow": {"nodes": [{"id": "gate", "kind": "approval"}], "edges": []}
            },
        }
        self.call("save", key, etag=a["etag"], doc=doc)
        token = self.call("simulate", key, doc=doc)["simulation"]
        run = self.call("run.start", key, simulation=token)
        self.assertEqual(self.call("run.list", other), [])
        self.assertEqual(self.call("run.status", key)["id"], run["id"])
        self.assertTrue(
            next(
                p
                for p in self.call("projects.list")["projects"]
                if p["path"] == str(self.a)
            )["run"]
        )

    def test_preferences_create_defaults_and_startup(self):
        self.call("projects.open", path=str(self.b))
        self.call(
            "settings.save",
            settings={
                "default": str(self.a),
                "language": "en",
                "theme": "dark",
                "template": {"name": "python-project", "version": 1},
                "routing": {"tokens": 3500},
            },
        )
        project = self.call("projects.create", path=str(self.home), name="example")
        doc = self.call("state", project["workspace"])["doc"]
        self.assertEqual(doc["mode"], "new")
        self.assertEqual(doc["studio"]["template"]["version"], 1)
        self.assertEqual(doc["routing"]["tokens"], 3500)
        self.assertFalse((self.b / ".agentc").exists())
        self.call("projects.create", expected=400, path=str(self.home), name="example")
        self.call(
            "projects.create", expected=400, path=str(self.home), name="../escape"
        )
        self.start()
        self.assertEqual(self.call("state")["path"], str(self.a))
        self.assertEqual(self.call("settings.get")["theme"], "dark")
        self.start(self.b)
        self.assertEqual(self.call("state")["path"], str(self.b))
        self.call("settings.reset")
        self.start()
        self.assertEqual(self.call("state")["path"], str(self.b))
        self.assertEqual(self.call("settings.get")["default"], "")

    def test_picker_moved_missing_and_private_paths(self):
        with patch("studio_projects.pick", return_value={"path": str(self.b)}):
            self.assertEqual(self.call("projects.pick")["path"], str(self.b))
        alias = self.home / "alias"
        alias.symlink_to(self.a)
        self.call("projects.open", path=str(alias))
        self.assertEqual(len(self.call("projects.list")["projects"]), 1)
        self.call("projects.update", path=str(self.a), pinned=True)
        moved = self.a.rename(self.home / "moved")
        self.assertFalse(self.call("projects.list")["projects"][0]["available"])
        self.call("projects.update", path=str(self.a), newPath=str(moved))
        self.assertTrue(self.call("projects.list")["projects"][0]["pinned"])
        self.call("projects.remove", path=str(moved))
        self.assertTrue(moved.is_dir())
        self.call("projects.open", expected=400, path=str(self.home))
        self.call("projects.open", expected=400, path=str(self.home / ".config/agentc"))
        (self.b / ".agentc").symlink_to(moved)
        self.call("projects.open", expected=400, path=str(self.b))
        self.call("settings.save", expected=400, settings={"secret": "invalid"})
        self.call(
            "settings.save",
            expected=400,
            settings={"routing": {"assign": {"Developer": "bogus"}}},
        )

    def test_no_project_and_invalid_explicit_path_show_picker(self):
        self.call("projects.remove", path=str(self.a))
        self.start()
        self.assertEqual(self.call("projects.list")["initial"], "")
        self.call("state", expected=400)
        self.call("projects.open", path=str(self.b))
        self.b.rename(self.home / "moved")
        self.start()
        listing = self.call("projects.list")
        self.assertFalse(listing["initial"])
        self.assertFalse(listing["projects"][0]["available"])
        self.assertTrue(listing["error"])

    def test_preferences_are_private_and_login_checks_are_redacted(self):
        file = self.home / ".config/agentc/studio.json"
        self.assertEqual(file.stat().st_mode & 0o077, 0)
        with (
            patch("shutil.which", return_value="/fake/tool"),
            patch(
                "subscription_runner._check_login",
                side_effect=[None, PermissionError("private account")],
            ),
        ):
            report = self.call("settings.hosts")
        self.assertEqual(report["codex"], "verified")
        self.assertEqual(report["claude"], "unverified")
        self.assertNotIn("private account", json.dumps(report))
        target = self.home / "settings-backup"
        file.rename(target)
        file.symlink_to(target)
        self.call("settings.reset", expected=400)
        self.assertTrue(file.is_symlink())

    def test_recent_limit_excludes_pins(self):
        self.call("projects.update", path=str(self.a), pinned=True)
        for i in range(21):
            path = self.home / str(i)
            path.mkdir()
            self.call("projects.open", path=str(path))
        projects = self.call("projects.list")["projects"]
        self.assertEqual(len(projects), 21)
        self.assertTrue(projects[0]["pinned"])
        self.assertEqual(projects[1]["name"], "20")
        self.assertNotIn("0", [p["name"] for p in projects])
