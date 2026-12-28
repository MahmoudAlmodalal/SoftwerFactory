import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "skills/agentc/scripts/quality.py"


class QualityTest(unittest.TestCase):
    def test_missing_browser_log_or_ambiguous_identity_blocks(self):
        self.record()
        self.evidence.pop("page_errors", None)
        self.assertFalse(self.evaluate()["merge_allowed"])
        self.contract["developer"] = " tester "
        self.assertFalse(self.call("freeze")["merge_allowed"])

    def test_browser_crash_missing_preview_and_cleanup(self):
        self.contract["preview"] = True
        self.record()
        self.evidence["page_errors"] = ["private-room"]
        result = self.evaluate()
        self.assertEqual(result["gates"]["code"], "passed")
        self.assertCountEqual(result["failed"]["product"], ["browser", "preview"])
        self.evidence["page_errors"] = []
        preview = {
            "isolated": True,
            "available": True,
            "removed": False,
            "redacted": True,
            "screenshot_sha256": "a" * 64,
            "raw": "private-room",
        }
        self.evidence["preview"] = preview
        self.assertFalse(self.evaluate()["merge_allowed"])
        preview["removed"] = True
        self.assertEqual(self.evaluate()["screenshot_sha256"], "a" * 64)
        self.assertTrue(self.evaluate()["merge_allowed"])
        preview["redacted"] = False
        self.assertFalse(self.evaluate()["merge_allowed"])

    def test_cli_requires_command_journey_and_reasons_for_skips(self):
        self.contract.update(
            platform="cli", exemptions={"accessibility": "no interactive output"}
        )
        self.record()
        checks = self.evidence["checks"]
        del checks["browser"], checks["accessibility"]
        self.assertEqual(self.evaluate()["failed"]["product"], ["command"])
        checks["command"] = "passed"
        report = self.evaluate()
        self.assertTrue(report["merge_allowed"])
        self.assertEqual(report["exemptions"]["accessibility"], "no interactive output")
        self.contract["exemptions"]["accessibility"] = " "
        self.assertFalse(self.call("freeze")["merge_allowed"])

    def test_reproducible_blockers_and_sanitized_advice(self):
        self.record()
        finding = {"requirement": "R1", "kind": "advice", "detail": "private-room"}
        self.evidence["reviews"]["combined"]["findings"].append(finding)
        report = self.evaluate()
        self.assertTrue(report["merge_allowed"])
        self.assertEqual(report["advice"], [{"role": "combined", "requirement": "R1"}])
        finding["kind"] = "blocker"
        self.assertIn("invalid-review", self.evaluate()["failed"]["acceptance"])
        finding.update(evidence="private-room", reproduce="reserve twice")
        self.assertEqual(
            self.evaluate()["blockers"], [{"role": "combined", "requirement": "R1"}]
        )
        self.assertFalse(self.evaluate()["merge_allowed"])
        self.evidence["scan"] = "AGENTC_TEST_SECRET=private-room"
        result = self.evaluate()
        self.assertIn("secrets", result["failed"]["security"])
        self.assertIn("review-deferred", result["failed"]["acceptance"])

    def test_only_independent_sessions_can_confirm_hidden_acceptance(self):
        self.contract.update(workflow="full", risks=["auth", "ui"])
        self.record()
        (self.project / "test.json").write_text('{"outcomes":[[201,409]]}')
        self.evidence["outcomes"] = [[201, 201]]
        self.assertIn("hidden", self.evaluate()["failed"]["acceptance"])
        self.evidence["outcomes"] = [[201, 409]]
        roles = ["spec", "code", "security", "ux"]
        self.assertCountEqual(self.evaluate()["failed"]["acceptance"], roles)
        reviews = self.evidence["reviews"]
        for role in roles:
            reviews[role] = {"session": role, "verdict": "approved", "findings": []}
        self.assertTrue(self.evaluate()["merge_allowed"])
        for session in ("worker", "tester", "spec", ""):
            reviews["code"]["session"] = session
            self.assertFalse(self.evaluate()["merge_allowed"])
        reviews["code"]["session"] = "code"
        self.evidence["evaluator"] = "worker"
        self.assertFalse(self.evaluate()["merge_allowed"])

    def record(self):
        self.revision = {
            "head": "1" * 40,
            "base": "2" * 40,
            "candidate": "3" * 40,
            "policy": "v1",
            "acceptance": self.call("freeze")["acceptance"],
        }
        self.evidence = {
            "revision": self.revision.copy(),
            "evaluator": "tester",
            "checks": dict.fromkeys(
                [
                    "format",
                    "lint",
                    "types",
                    "build",
                    "unit",
                    "integration",
                    "regression",
                    "secrets",
                    "dependencies",
                    "journey",
                    "browser",
                    "accessibility",
                    "performance",
                ],
                "passed",
            ),
            "reviews": {
                "combined": {"session": "reader", "verdict": "approved", "findings": []}
            },
            "outcomes": [[201, 409]],
            "page_errors": [],
        }

    def evaluate(self, attempt=1):
        path = self.root / "evidence.json"
        path.write_text(json.dumps(self.evidence))
        args = [item for k, v in self.revision.items() for item in ("--" + k, v)]
        return self.call(
            "evaluate", "--evidence", str(path), "--attempt", str(attempt), *args
        )

    def test_only_five_fresh_gates_allow_fixture_merge(self):
        self.record()
        report = self.evaluate()
        self.assertTrue(report["merge_allowed"])
        self.assertEqual(
            report["gates"],
            dict.fromkeys(
                ["code", "tests", "security", "acceptance", "product"], "passed"
            ),
        )
        for key in self.revision:
            self.evidence["revision"][key] = "old"
            self.assertFalse(self.evaluate()["merge_allowed"], key)
            self.evidence["revision"][key] = self.revision[key]
        del self.evidence["checks"]["regression"]
        self.assertEqual(self.evaluate()["status"], "repair")
        self.assertEqual(self.evaluate(3)["status"], "escalate")
        self.contract["cases"][0]["data"] = "replaced"
        self.assertEqual(self.evaluate()["status"], "stale")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "repo"
        self.project.mkdir()
        self.contract = {
            "requirements": {"R1": "Only one concurrent reservation succeeds"},
            "cases": [
                {
                    "requirement": "R1",
                    "data": "private-room",
                    "before": [201, 201],
                    "reference": [201, 409],
                    "expected": [201, 409],
                }
            ],
            "developer": "worker",
            "evaluator": "tester",
            "platform": "web",
            "workflow": "pilot",
            "risks": [],
            "exemptions": {},
            "preview": False,
        }
        self.file = self.root / "contract.json"

    def call(self, *args):
        self.file.write_text(json.dumps(self.contract))
        result = subprocess.run(
            [
                sys.executable,
                str(CLI),
                "--project",
                str(self.project),
                "--contract",
                str(self.file),
                *args,
            ],
            capture_output=True,
            check=True,
            text=True,
        )
        self.assertNotIn("private-room", result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_freeze_requires_red_then_green_outside_worker(self):
        frozen = self.call("freeze")
        self.assertEqual(frozen["requirements"], self.contract["requirements"])
        self.assertEqual(len(frozen["acceptance"]), 64)
        case = self.contract["cases"][0]
        case["reference"] = case["before"]
        self.assertFalse(self.call("freeze")["merge_allowed"])
        case["before"] = case["reference"] = case["expected"]
        self.assertFalse(self.call("freeze")["merge_allowed"])
        case["before"] = [201, 201]
        self.file = self.project / "contract.json"
        self.assertFalse(self.call("freeze")["merge_allowed"])
