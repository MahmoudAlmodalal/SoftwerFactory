import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import factory
import factory_planner as planner


def draft(goal):
    plan = factory.plan_goal(goal, factory.sources())
    return planner.draft(goal, plan["board"]["features"], plan["pending"])


A = {"id": "records", "title": "Record persisted data", "acceptance": "Reload preserves the record"}
B = {"id": "search", "title": "Search stored records", "acceptance": "Find matching records",
     "depends": ["records"]}


class Planner(unittest.TestCase):
    def test_freeform_and_dependent_export(self):
        rows = draft("Build a Markdown editor and export PDFs")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["title"], "export PDFs")
        self.assertEqual(rows[1]["depends"], [rows[0]["id"]])
        self.assertEqual(rows[2]["id"], "integration")
        self.assertEqual(rows, planner.validate_plan(rows))

    def test_extend_local_plan_and_bound_external_work(self):
        rows = draft("حجز موعد عيادة مع إشعار وتصدير PDF")
        index = {row["id"]: row for row in rows}
        self.assertEqual(index["messages"]["depends"], ["booking"])
        self.assertIn("booking", index["export"]["depends"])
        self.assertEqual(index["booking"]["allowed_paths"], ["src/booking.js", "tests/booking.test.js"])
        self.assertEqual(set(rows[-1]["depends"]), set(index) - {"integration"})

    def test_education_requires_two_independent_records_before_exam(self):
        goal = "منصة تعليمية فيها طلاب ومدرسين وامتحانات ودفع إلكتروني"
        rows = draft(goal)
        info = planner.brief(goal, rows)
        index = {c["id"]: c for c in info["architecture"]["components"]}
        self.assertNotIn("cart", index)
        self.assertEqual(index["students"]["wave"], index["teachers"]["wave"])
        self.assertEqual(index["exams"]["depends"], ["students", "teachers"])
        self.assertGreater(index["exams"]["wave"], index["students"]["wave"])
        self.assertEqual(info["prd"]["requirements"][-1]["id"], "integration")

    def test_scope_and_phrases_are_stable(self):
        first = draft("متجر مع سلة ودفع ولوحة إدارة")
        self.assertEqual([f["depends"] for f in first if f["id"] == "payments"], [["checkout"]])
        self.assertEqual([f["id"] for f in first].count("payments"), 1)
        self.assertEqual(draft("Plan events and plan events"), draft("Plan events"))

    def test_import_orders_untrusted_features_and_adds_integration(self):
        rows = planner.validate_plan(json.dumps({"features": [B, A]}))
        self.assertEqual([f["id"] for f in rows], ["records", "search", "integration"])
        self.assertEqual(rows, planner.validate_plan({"features": rows}))
        self.assertEqual(rows[-1]["depends"], ["records", "search"])

    def test_rejects_privileges_cycles_bad_fields_and_excessive_work(self):
        for bad in (
            [], [B], [A, A], [A, dict(A, id="Records")], [dict(A, depends=["search"]), B],
            [dict(A, acceptance=None)], [dict(A, id=".")], [dict(A, host="codex")],
            [dict(A, skills=["tdd"])], [dict(A, depends=[{}])], [dict(A, depends="records")],
            [dict(A, id="integration")], [dict(A, title="  ")], [dict(A, permissions={})],
            {"features": [A], "command": "run"}, '{"features":[],"features":[]}',
            [dict(A, id=f"f{i}") for i in range(49)],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                planner.validate_plan(bad)

    def test_rejects_unsafe_or_ambiguous_writes(self):
        for path in (".env", ".git/config", "src/../x.py", "/tmp/a.py", "src/*.py",
                     "private.key", "node_modules/a.js", "src", "foo\\bar.py", None, ".agentc/run.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                planner.validate_plan([dict(A, allowed_paths=[path])])
        shared = ["src/api.py"]
        with self.assertRaises(ValueError):
            planner.validate_plan([dict(A, allowed_paths=shared), dict(B, allowed_paths=shared, depends=[])])
        result = planner.validate_plan([dict(A, allowed_paths=shared), dict(B, allowed_paths=shared)])
        self.assertEqual(result[1]["allowed_paths"], shared)
