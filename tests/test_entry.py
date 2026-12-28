import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class Entry(unittest.TestCase):
    def test_entry(self):
        with TemporaryDirectory() as tmp:
            for host in (".agents", ".claude"):
                cmd = [
                    sys.executable,
                    host + "/skills/agentc/scripts/agentc.py",
                    "--project",
                    tmp,
                ]

                def call(*options, cmd=cmd):
                    return json.loads(subprocess.check_output([*cmd, *options]))

                self.assertIn("new", call()["menu"])
                Path(tmp, "README.md").touch()
                self.assertIn("existing", call()["menu"])
                self.assertEqual(
                    call("--request", "أصلح مشكلة تسجيل الدخول")["answers"]["mode"],
                    "repair",
                )
                self.assertFalse(Path(tmp, ".agentc").exists())
                Path(tmp, "README.md").unlink()

    def test_resume_across_hosts(self):
        with TemporaryDirectory() as tmp:
            answer = Path(tmp, "answer.json")
            answer.write_text(
                json.dumps(
                    {
                        "mode": "existing",
                        "name": "School",
                        "domain": "education",
                        "deferred": ["stack"],
                    }
                )
            )
            Path(tmp, "package-lock.json").touch()
            Path(tmp, "yarn.lock").touch()

            def call(host, *args):
                return json.loads(
                    subprocess.check_output(
                        [
                            sys.executable,
                            host + "/skills/agentc/scripts/agentc.py",
                            "--project",
                            tmp,
                            *args,
                        ]
                    )
                )

            first = call(".agents", "--input", str(answer), "--save")
            resumed = call(".claude", "--request", "resume")
            self.assertEqual(first["answers"], resumed["answers"])
            self.assertTrue(resumed["observed"]["conflicts"])
            self.assertEqual(resumed["domain_pack"]["id"], "education")
            self.assertNotIn("stack", resumed["questions"])

    def test_review_stack_difference_and_reopen_on_change(self):
        with TemporaryDirectory() as tmp:
            Path(tmp, "package.json").write_text('{"dependencies":{"react":"19"}}')

            def call(data, *args):
                return json.loads(subprocess.check_output(
                    [sys.executable, ".agents/skills/agentc/scripts/agentc.py",
                     "--project", tmp, "--input", "-", *args], input=json.dumps(data).encode()
                ))

            first = call({"mode": "existing", "stack": "Vue"})
            diff = first["observed"]["conflicts"][0]
            self.assertIn(diff["id"], first["questions"])
            self.assertEqual(diff["sources"], ["package.json"])
            self.assertFalse(Path(tmp, ".agentc").exists())
            call({"mode": "existing", "stack": "Vue",
                  "decisions": {diff["id"]: "preserve"}}, "--save")
            saved = call({})
            self.assertEqual(saved["answers"]["stack"], "Vue")
            self.assertNotIn(diff["id"], saved["questions"])
            self.assertIsNone(call({"stack": "Angular"})["observed"]["conflicts"][0]["decision"])
