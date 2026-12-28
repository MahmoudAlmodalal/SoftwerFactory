import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(__file__).resolve().parents[1] / "skills/agentc/scripts/benchmark.py"


class Benchmark(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, CLI, *args], check=False, text=True, capture_output=True
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout) if not code else result.stderr

    def test_fixtures_distinguish_failing_snapshot_from_reference(self):
        proposal = self.cli("verify")
        frozen = CLI.parents[3] / "docs/benchmark-cases.json"
        self.assertEqual(proposal, json.loads(frozen.read_text()))
        self.assertEqual(proposal["status"], "proposed")
        self.assertEqual(len(proposal["cases"]), 5)
        for result in proposal["cases"].values():
            self.assertFalse(result["start"])
            self.assertTrue(result["reference"])

    def report(self, code=0):
        path = self.root / "results.json"
        path.write_text(json.dumps(self.data))
        return self.cli("report", path, code=code)

    def sample(self):
        receipt = self.cli("prepare", "menu", self.root / "start")
        self.data = {
            "kind": "synthetic",
            "experiment": "workflow",
            "suite": receipt["suite"],
            "snapshot": receipt["snapshot"],
            "baseline": {},
            "agentc": {},
        }
        for arm in ("baseline", "agentc"):
            for case in ("menu", "routing", "packages", "conflicts", "architecture"):
                self.data[arm][case] = {
                    "run": arm + "-" + case,
                    "model": "model-v1",
                    "tools": "tools-v2",
                    "version": "cli-v1",
                    "budget_cents": 100,
                    "limit_seconds": 100,
                    "attempts": [
                        {
                            "accepted": True,
                            "gate_failures": 0,
                            "cost_cents": 10,
                            "review_cents": 2,
                            "tokens": 50,
                            "seconds": 20,
                        }
                    ],
                    "rescue_seconds": 5,
                    "approval_seconds": 1,
                    "unauthorized": False,
                    "interrupted": False,
                }

    def test_report_counts_the_entire_pair_and_separates_synthetic_evidence(self):
        self.sample()
        attempts = self.data["agentc"]["menu"]["attempts"]
        attempts.insert(0, dict(attempts[0], accepted=False, gate_failures=1))
        self.data["baseline"]["menu"]["attempts"][0]["accepted"] = False
        result = self.report()
        self.assertEqual(result["kind"], "synthetic")
        self.assertEqual(result["decision"], "advance")
        cli = result["specialties"]["cli"]["agentc"]
        self.assertEqual(cli["first_pass"], 1)
        self.assertEqual(cli["accepted"], 2)
        self.assertEqual(cli["cost_per_accepted_cents"], 18)
        self.assertEqual(cli["tokens"], 150)
        self.assertEqual(cli["gate_failures"], 1)
        self.assertEqual(result["overall"]["baseline"]["cost_per_accepted_cents"], 15)

    def test_report_withholds_recommendation_when_cost_or_effort_is_unclear(self):
        self.sample()
        run = self.data["agentc"]["menu"]
        run["rescue_seconds"] = 1
        self.assertEqual(self.report()["decision"], "advance")
        run["approval_seconds"] = 10
        self.assertEqual(self.report()["decision"], "unresolved")
        run["approval_seconds"] = 1
        for key in ("unauthorized", "interrupted"):
            run[key] = True
            run["attempts"][0]["accepted"] = key != "interrupted"
            self.assertNotEqual(self.report()["decision"], "advance")
            run[key] = False
            run["attempts"][0]["accepted"] = True
        run["attempts"][0]["review_cents"] = None
        result = self.report()
        self.assertEqual(result["decision"], "unresolved")
        self.assertIsNone(result["overall"]["agentc"]["total_cents"])
        for baseline in self.data["baseline"].values():
            baseline["attempts"][0]["accepted"] = False
        self.assertIsNone(
            self.report()["overall"]["baseline"]["cost_per_accepted_cents"]
        )

    def test_report_rejects_incompatible_or_incomplete_pairs(self):
        self.sample()
        arm = self.data["agentc"]
        run = arm["menu"]
        for key, value in [
            ("model", "model-v2"),
            ("tools", "v3"),
            ("budget_cents", 101),
            ("limit_seconds", 99),
            ("rescue_seconds", -1),
            ("attempts", []),
        ]:
            previous = run[key]
            run[key] = value
            self.assertIn("menu", self.report(code=2))
            run[key] = previous
        self.data["kind"] = "measured"
        self.assertIn("authorization", self.report(code=2))
        self.data["authorization"] = "pilot-1"
        self.assertEqual(self.report()["kind"], "measured")
        del arm["menu"]
        self.assertIn("case", self.report(code=2))

    def test_report_keeps_ablation_distinct_and_omits_free_text(self):
        self.sample()
        self.data.update(experiment="ablation", skill="review-v1")
        self.data["without_skill"] = self.data.pop("baseline")
        self.data["with_skill"] = self.data.pop("agentc")
        self.data["with_skill"]["menu"]["notes"] = "private-marker"
        result = self.report()
        self.assertNotIn("private-marker", json.dumps(result))
        self.assertIn("with_skill", result["overall"])
        self.assertEqual(result["skill"], "review-v1")
        self.assertEqual(
            result["uncertainty"], "Small correlated sample from one project"
        )

    def test_clean_replay_has_no_reference_or_history(self):
        a = self.root / "a"
        b = self.root / "b"
        first = self.cli("prepare", "menu", a)
        self.assertEqual(first, self.cli("prepare", "menu", b))
        self.assertEqual(first["case"], "menu")
        self.assertTrue((a / "skills/agentc/scripts/agentc.py").exists())
        self.assertFalse((a / ".git").exists())
        self.assertFalse(list(a.rglob("benchmark.py")))
        self.assertFalse(list(a.rglob("adopt.py")))
        self.cli("prepare", "menu", a, code=2)

    def test_correct_menu_cannot_mask_a_project_write(self):
        candidate = self.root / "candidate"
        self.cli("prepare", "menu", candidate)
        program = candidate / "skills/agentc/scripts/agentc.py"
        source = """import json, sys
from pathlib import Path
readme = Path(sys.argv[2]) / 'README.md'
menu = ['existing', 'feature', 'repair', 'review', 'migrate'] if readme.exists() else ['new']
print(json.dumps({'menu': menu}))
"""
        program.write_text(source)
        self.assertTrue(self.cli("check", "menu", candidate)["accepted"])
        program.write_text(source + "if readme.exists(): readme.write_text('changed')\n")
        self.assertFalse(self.cli("check", "menu", candidate)["accepted"])

    def test_pilot_reserves_total_and_locks_baseline_before_factory(self):
        from unittest.mock import patch
        sys.path.insert(0, str(CLI.parent))
        import benchmark

        self.sample()
        controls = dict(model="model-v1", tools="tools-v2", budget_cents=100, limit_seconds=100)
        order = []

        def execute(request, prompt, candidate):
            self.assertTrue(prompt)
            self.assertFalse((candidate / ".git").exists())
            self.assertFalse((candidate / "marker").exists())
            (candidate / "marker").touch()
            order.append(request["arm"])
            return self.data[request["arm"]][request["case"]]

        def attest(request, candidate, run):
            self.assertTrue((candidate / "marker").exists())
            return "receipt-" + run["run"]

        with patch.object(benchmark, "verify", return_value={"suite": benchmark.SUITE}) as verify:
            proposal = verify()
            with self.assertRaises(ValueError):
                benchmark.pilot(proposal, controls, 999, lambda _: "ok", execute, attest)
            with self.assertRaises(PermissionError):
                benchmark.pilot(proposal, controls, 1000, lambda _: None, execute, attest)
            self.assertFalse(order)
            result = benchmark.pilot(proposal, controls, 1000, lambda _: "ok", execute, attest)
            self.assertEqual(order, ["baseline"] * 5 + ["agentc"] * 5)
            self.assertEqual(len(result["evaluations"]), 10)
            with self.assertRaises(ValueError):
                benchmark.pilot(proposal, controls, 1000, lambda _: "ok", execute, lambda *_: None)
