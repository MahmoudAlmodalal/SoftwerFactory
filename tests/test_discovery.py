import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/agentc/scripts"
sys.path.insert(0, str(SCRIPTS))
import agentc
import wizard


class Discovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.example = json.loads((ROOT / "examples/clinic.json").read_text())

    def run_cli(self, *args, answers=None):
        cmd = [
            sys.executable,
            str(SCRIPTS / "agentc.py"),
            "--project",
            str(self.root),
            *args,
        ]
        if answers:
            cmd.extend(["--input", "-"])
        return subprocess.run(
            cmd, input=json.dumps(answers), capture_output=True, text=True, check=False
        )

    def test_preview_read_only_and_resume(self):
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertFalse(list(self.root.iterdir()))
        first = self.run_cli(
            "--save", answers={"name": "صالون", "goal": "حجز", "stack": "Flutter"}
        )
        self.assertIn("conflict", json.loads(first.stdout)["questions"])
        second = json.loads(self.run_cli(answers={"conflict": "الأول"}).stdout)
        self.assertEqual(second["answers"]["name"], "صالون")
        self.assertNotIn("conflict", second["questions"])
        self.assertIn("mobile", second["gaps"])

    def test_stack_and_dedup(self):
        p = agentc.preview(self.example)
        props = p["proposals"]
        self.assertEqual(len(props), len({r["responsibility"] for r in props}))
        self.assertFalse(p["activated"])
        self.assertTrue(
            {"react-best-practices", "django-package-per-layer"}
            <= {r["id"] for r in props}
        )
        self.assertNotIn("web", agentc.preview({"stack": "React Native"})["signals"])
        self.assertIn(
            "exam_timeout", agentc.preview({"goal": "منصة امتحانات"})["questions"]
        )

    def test_explicit_choices_and_missing(self):
        p = agentc.preview({"diagrams": "data,network", "goal": "طلب حجز"})
        self.assertEqual(set(p["diagrams"]["missing"]), {"data", "network"})
        self.assertFalse(p["diagrams"]["selected"] == p["diagrams"]["recommended"])
        self.assertNotEqual(
            self.run_cli(
                "--generate", "--diagrams", "../outside", answers=self.example
            ).returncode,
            0,
        )

    def test_interview(self):
        a = dict(self.example)
        del a["conflict"]
        with (
            patch("builtins.input", side_effect=["الطلب الأول", "1،2", "1"]),
            patch("builtins.print"),
        ):
            self.assertTrue(wizard.run(a, agentc.preview, lambda: None))
        self.assertEqual(a["diagrams"], "context,journey")
        self.assertEqual(a["conflict"], "الطلب الأول")

    def test_only_requested_and_no_overwrite(self):
        with patch.object(agentc, "render", return_value="No renderer"):
            p = agentc.preview(
                dict(self.example, diagrams="context,journey", services=[])
            )
            agentc.generate(self.root, p)
            revision = Path(p["revision"])
            self.assertEqual(
                {x.stem for x in (revision / "diagrams").iterdir()},
                {"context", "journey"},
            )
            self.assertIn("موظف الاستقبال", (revision / "brief.md").read_text())
            self.assertIn("[]", (revision / "brief.md").read_text())
            second = agentc.preview(dict(self.example, diagrams="none"))
            agentc.generate(self.root, second)
            self.assertFalse((Path(second["revision"]) / "diagrams").exists())
            self.assertTrue(revision.exists())

    def test_symlink_boundary(self):
        (self.root / ".agentc").symlink_to(self.root)
        self.assertNotEqual(self.run_cli("--save").returncode, 0)
        self.assertFalse((self.root / "discovery").exists())
