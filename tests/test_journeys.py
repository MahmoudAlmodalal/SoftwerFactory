"""T89 offline rehearsal. GitHub and reviewers are synthetic, not release evidence."""

import json
import subprocess
import sys
from pathlib import Path

from test_operations import ROOT, ReleaseFixture, delivery


class JourneyTests(ReleaseFixture):
    def invoke(self, script, *args, answers=None):
        return json.loads(subprocess.check_output(
            [sys.executable, "-B", script, "--project", self.project, *args],
            input=json.dumps(answers).encode() if answers is not None else None,
            cwd=self.project, env={"HOME": str(self.root), "PATH": ""},
        ))

    def journey(self, mode):
        existing = mode == "existing"
        manifest = self.project / "package.json"
        original = '{"dependencies":{"react":"18"}}'
        if existing:
            manifest.write_text(original)
        setup = ROOT / "setup_agentc.py"
        self.invoke(setup, "install", "--apply")
        self.assertTrue(self.invoke(setup, "doctor")["installed"])

        # Two fresh CLI processes resume the same interview via the installed aliases.
        brief = json.loads((ROOT / "examples/clinic.json").read_text())
        features = json.loads((ROOT / "examples/clinic-roadmap.json").read_text())["features"]
        brief.update(mode=mode, preserve="Booking receipts", diagrams="context",
                     features=features[:1])
        command = "skills/agentc/scripts/agentc.py"
        first = self.invoke(self.project / ".agents" / command, "--input", "-", "--plan",
                            answers=brief)
        second = self.invoke(self.project / ".claude" / command, "--input", "-", "--plan",
                             answers={"features": features[:2]})
        if existing:
            self.assertTrue(first["observed"]["evidence"])
        self.assertNotEqual(first["revision"], second["revision"])
        revision = Path(second["revision"])
        impact = json.loads((revision / "impact.json").read_text())
        self.assertEqual(impact["preserved"], ["SLOTS"])
        self.assertEqual(impact["affected"], ["BOOK"])
        backlog = second["phase2"]["backlog"]["features"]
        self.assertEqual([feature["id"] for feature in backlog], ["SLOTS", "BOOK"])

        # Deliver a static guide to the revised scope, not a live booking service.
        titles = "".join(f"<li>{feature['title']}</li>" for feature in backlog)
        guide = {
            "index.html": f"<h1>Release 2</h1><ul>{titles}</ul>",
            "README.md": "Open index.html to review the planned clinic features.",
            "LICENSE": "Apache-2.0",
            "NOTES.md": backlog[1]["acceptance"],
            "TESTS.md": "Verify both SLOTS and BOOK titles appear in order.",
            "ARCHITECTURE.md": "Static HTML. No backend.",
            "MAINTENANCE.md": "Restore the approved package by digest.",
            "KNOWN-ISSUES.md": "The page does not accept bookings.",
        }
        self.prepare_release({name: text.encode() for name, text in guide.items()})
        package, report = self.stage()
        self.assertTrue(self.migration["restored"])
        self.flow.publish("R2", report, "v1", self.pin)
        merge = delivery.request_release(self.flow, "R2", package, lambda _: 2,
                                         repository=self.remote.gitdir, policy="v1")
        digest = delivery.digest(package)
        self.policy.approve("owner", "deploy", "test", digest)
        target = delivery.Target(self.policy)
        with self.assertRaises(ConnectionError):
            target.deploy("owner", package, merge, interrupt=True)
        target = delivery.Target(self.policy)
        receipt = target.deploy("owner", package, merge)
        self.assertEqual(receipt["release"], digest)
        self.assertEqual(len(self.remote.merges), 1)
        self.assertEqual(receipt["merged"], self.remote.refs["main"])

        # Losing the installed directory must not grant permission to restore it.
        target.active_path().rename(self.root / "offline")
        with self.assertRaises(PermissionError):
            target.restore_installation("owner", digest)
        self.policy.approve("owner", "restore", "test", digest)
        target.restore_installation("owner", digest)
        self.assertEqual(target.live(), digest)
        self.assertEqual(len(self.remote.merges), 1)
        self.invoke(setup, "uninstall", "--apply")
        handover = self.root / "handover"
        with self.assertRaises(ValueError):
            delivery.install(package + b" ", digest, handover)
        self.assertFalse(handover.exists())
        delivery.install(package, digest, handover)
        expected = {**guide, "config.json": '{"mode":"static"}'}
        for folder in (target.active_path(), handover):
            self.assertEqual({p.name: p.read_text() for p in folder.iterdir()}, expected)
        if existing:
            self.assertEqual(manifest.read_text(), original)
            self.assertEqual(self.remote.git("show", receipt["merged"] + ":package.json"), original)
        else:
            self.assertFalse(manifest.exists())

    def test_new_project(self):
        self.journey("new")

    def test_existing_project(self):
        self.journey("existing")
