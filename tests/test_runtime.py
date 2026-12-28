import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/agentc/scripts"
sys.path.insert(0, str(SCRIPTS))
from policy import Policy
from design_gate import DecisionStore, fingerprint


def task(key, path, code=None):
    return {
        "id": key,
        "views": {"overview":"v1"},
        "scope": [path],
        "acceptance": ["write artifact"],
        "paths": [path],
        "budget": 4,
        "attempts": [
            {
                "worker": "a",
                "cost": 1,
                "code": code or f"open({path!r},'w').write('done')",
            }
        ],
    }


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.repo = root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "x").write_text("original")
        self.git("add", "x")
        self.git(
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-qm",
            "base",
        )
        self.gate = Policy(root / "store", self.repo)
        self.gate.configure("owner", "1")
        self.design=DecisionStore(self.gate)
        self.design.review("dev","reviewer","overview","v1","proof","options","verified")
        self.design.decide("owner","overview","v1","approve")
        self.file = root / "manifest.json"
        self.plan = {
            "id": "demo",
            "budget": 8,
            "parallel": 3,
            "tasks": [task("X", "x")],
        }
        self.cmd = [
            sys.executable,
            str(SCRIPTS / "runtime.py"),
            "--actor",
            "owner",
            "--project",
            str(self.repo),
            "--store",
            str(root / "store"),
            "--manifest",
            str(self.file),
        ]

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo)

    def call(self, *args):
        pending = self.file.with_suffix(".tmp")
        pending.write_text(json.dumps(self.plan))
        pending.replace(self.file)
        return json.loads(subprocess.check_output(self.cmd + list(args)))

    def approve(self):
        preview = self.call("plan")
        for item in self.plan["tasks"]:
            self.design.authorize("owner",item["id"],item)
        self.gate.approve("owner", "run", "demo", preview["revision"])
        return preview

    def test_authorizations(self):
        item=self.plan["tasks"][0]
        self.approve()
        self.gate.revoke("owner","task","X",fingerprint(item))
        self.assertEqual(self.call("run")["status"],"blocked")
        self.design.authorize("owner","X",item)
        self.design.decide("owner","overview","v1","defer")
        self.assertEqual(self.call("resume")["status"],"blocked")
        self.assertEqual(self.call("status")["used"],0)

    def test_denial_does_not_reserve_or_block_another_task(self):
        self.plan["parallel"] = 1
        self.plan["tasks"].append(task("Y", "y"))
        self.approve()
        self.gate.revoke("owner", "task", "X", fingerprint(self.plan["tasks"][0]))
        result = self.call("run")
        self.assertFalse(result["tasks"]["X"]["approval"]["task_approved"])
        self.assertEqual(result["tasks"]["X"]["used"], 0)
        self.assertEqual(result["tasks"]["Y"]["used"], 1)

    def test_ancestors(self):
        self.plan["tasks"] += [
            dict(task("Y","y","open('y','w').write(open('x').read())"),depends=["X"]),
            dict(task("Z","z","assert open('x').read()==open('y').read()=='done';open('z','w').write('ok')"),depends=["X","Y"])]
        self.approve()
        result=self.call("run")["tasks"]
        self.assertEqual(result["Z"]["status"],"passed",result)
        self.assertEqual(result["Z"]["history"][0]["files"],["z"])

    def test_conflict(self):
        self.plan["tasks"] += [
            task("Y","x","open('x','w').write('other')"),
            dict(task("Z","z"),depends=["X","Y"])]
        self.approve()
        result=self.call("run")["tasks"]
        self.assertEqual(result["Z"]["status"],"blocked",result)

    def test_scope(self):
        self.assertEqual(self.approve()["ready"], ["X"])
        self.plan["tasks"][0]["attempts"][0]["code"] = "open('wrong','w').write('x')"
        self.assertEqual(self.call("run")["status"], "blocked")
        self.approve()
        self.assertEqual(self.call("run")["tasks"]["X"]["status"], "blocked")

    def test_schedule(self):
        self.plan["tasks"] += [
            task("Y", "y"),
            task("Z", "x"),
            dict(task("W", "w"), depends=["Y"]),
        ]
        self.assertEqual(self.approve()["ready"], ["X", "Y"])
        result = self.call("run")
        self.assertEqual(result["used"], 4)
        for key, wave in zip("XYZW", [1, 1, 2, 2]):
            row = result["tasks"][key]
            self.assertEqual(row["status"], "passed", row)
            evidence = row["history"][0]
            self.assertEqual(evidence["wave"], wave)
            self.assertIn("+done", Path(evidence["patch"]).read_text())
        self.assertEqual(self.git("status", "--porcelain"), b"")
        self.assertEqual(len(self.git("branch").splitlines()), 1)
        self.assertEqual(self.call("resume"), result)

    def test_attempts(self):
        self.plan["tasks"][0]["attempts"] = [
            {
                "code": f"raise SystemExit({i})",
                "worker": str(i),
                "alternative": "new approach",
                "cost": 1,
            }
            for i in range(1, 5)
        ]
        self.approve()
        self.call("run")
        self.call("resume")
        self.call("resume")
        row = self.call("resume")["tasks"]["X"]
        self.assertEqual(row["status"], "escalated")
        self.assertEqual([entry["returncode"] for entry in row["history"]], [1, 2, 3])

    def test_budget(self):
        self.plan["budget"] = 1
        self.plan["tasks"].append(task("Y", "y"))
        self.approve()
        self.assertEqual(self.call("run")["tasks"]["Y"]["status"], "budget")
        self.assertEqual(self.call("resume")["used"], 1)

    def test_pause(self):
        self.plan["tasks"] = [
            task("X", "x", "open('x','w').write('saved')\nwhile True: pass"),
            task("Y", "y"),
        ]
        self.approve()
        with subprocess.Popen(self.cmd + ["run"], stdout=subprocess.PIPE) as process:
            root = self.gate.vault / "runtime-demo"
            for _ in range(50):
                if (root / "Y-1.json").exists() and any(
                    p.read_text() == "saved" for p in root.glob("work-*/tree/x")
                ):
                    break
                time.sleep(0.05)
            self.call("pause", "--task", "X")
            row = json.loads(process.communicate(timeout=4)[0])["tasks"]["X"]
        self.assertEqual(row["status"], "paused")
        self.assertIn("+saved", Path(row["history"][0]["patch"]).read_text())
        result = self.call("cancel", "--task", "X")
        self.assertEqual(result["tasks"]["X"]["status"], "cancelled")
        self.assertEqual(result["tasks"]["Y"]["status"], "passed")
        self.assertFalse(list(root.glob("work-*")))

    def test_resume_after_worker_receipt(self):
        self.plan["tasks"].append(dict(task("Y", "y"), depends=["X"]))
        self.plan["tasks"][1]["attempts"][0]["worker"] = "second"
        self.plan["tasks"][1]["attempts"][0]["code"] = "raise SystemExit(7)"
        self.plan["tasks"][1]["attempts"].append(
            {
                "worker": "third",
                "cost": 1,
                "code": "open('y','w').write('ok')",
                "alternative": "replace implementation",
            }
        )
        self.approve()
        root = self.gate.vault / "runtime-demo"
        # Interrupt before the coordinator records the first worker's receipt.
        harness = self.file.parent / "interrupt.py"
        harness.write_text("""
import os, runpy, sys
from pathlib import Path
def interrupt(event, args):
    if event == 'os.rename':
        path = Path(args[1])
        if path.name == 'state.json' and (path.parent/'X-1.json').exists():
            os._exit(77)
sys.addaudithook(interrupt)
sys.argv.pop(0)
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0],run_name='__main__')
""")
        interrupted = subprocess.run(
            [sys.executable, str(harness), *self.cmd[1:], "run"], check=False
        )
        self.assertEqual(interrupted.returncode, 77)
        self.assertEqual(
            json.loads((root / "state.json").read_text())["tasks"]["X"]["status"],
            "running",
        )
        original = self.call("status")["tasks"]["X"]["history"][0]
        self.assertEqual(self.call("resume")["used"], 2)
        resumed = self.call("resume")
        self.assertEqual(resumed["used"], 3)
        self.assertEqual(resumed["tasks"]["X"]["history"], [original])
        self.assertEqual(resumed["tasks"]["Y"]["status"], "passed")
        self.assertEqual(
            [a["worker"] for a in resumed["tasks"]["Y"]["history"]], ["second", "third"]
        )
        Path(original["patch"]).write_text("tampered")
        self.assertEqual(self.call("resume")["tasks"]["X"]["status"], "unknown")

    def test_resources_and_task_budget(self):
        self.plan["tasks"] = [
            dict(task("X", "x"), resources=["db"]),
            dict(task("Y", "y"), resources=["db"]),
        ]
        self.assertEqual(self.call("plan")["ready"], ["X"])
        self.plan["tasks"][1]["attempts"][0]["cost"] = 5
        self.assertEqual(self.approve()["ready"], ["X"])
        self.assertEqual(self.call("run")["tasks"]["Y"]["status"], "budget")
