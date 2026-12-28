import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "skills/agentc/scripts/agentc.py"


class InterviewFlow(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.command = [sys.executable, str(CLI), "--project", project.name]

    def preview(self, *options, **answers):
        result = subprocess.run(
            [*self.command, "--input", "-", *options],
            check=False,
            input=json.dumps(answers),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_owner_interview_language_is_independent_of_bilingual_ui(self):
        ui = ["العربية RTL", "English LTR"]
        plan = self.preview(
            "--save",
            conversation_language="en",
            experience="nontechnical",
            goal="حجز موعد",
            languages=ui,
        )
        questions = plan["questions"]
        self.assertFalse({"goal", "languages", "stack"} & questions.keys())
        self.assertIn("same", questions["conflict"])
        self.assertIn("choose", questions["autonomy"])
        resumed = self.preview(conversation_language="ar", experience="technical")
        self.assertEqual(resumed["answers"]["languages"], ui)
        self.assertIn("تقنيات", resumed["questions"]["stack"])
        self.assertIn("الموعد", resumed["questions"]["conflict"])

    def test_english_wizard_defers_name_and_keeps_goal_on_resume(self):
        self.preview("--save", conversation_language="en", mode="new", goal="Bookings")
        session = subprocess.run(
            [*self.command, "--interview"],
            input="\n:q\n",
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("defer", session.stdout)
        self.assertNotIn("goal >", session.stdout)
        resumed = self.preview()
        self.assertIn("name", resumed["deferred"])
        self.assertNotIn("name", resumed["questions"])
        self.assertNotIn("name", self.preview(name="Desk")["deferred"])

    def test_new_session_asks_about_experience_before_technology(self):
        start = self.preview()["questions"]
        self.assertIn("conversation_language", start)
        self.assertIn("experience", start)
        self.assertNotIn("stack", start)
        known = self.preview(stack="Python", mode="migrate")["questions"]
        self.assertIn("preserve", known)
        self.assertFalse({"experience", "autonomy", "stack"} & known.keys())

    def test_failure_checks_keep_unknown_and_deferred_decisions_open(self):
        plan = self.preview(
            "--save",
            goal="Booking an exam",
            conversation_language="en",
            conflict="undecided",
            deferred=["exam_timeout"],
        )
        checks = plan["failure_checks"]
        self.assertIn("same slot", plan["questions"]["conflict"])
        self.assertIn("one booking", checks["conflict"]["proposed_test"])
        self.assertIsNone(checks["conflict"]["decision"])
        self.assertNotIn("exam_timeout", plan["questions"])
        self.assertIn("reconnect", checks["exam_timeout"]["proposed_test"])
        self.assertIsNone(checks["exam_timeout"]["decision"])
        updated = self.preview(conflict="First confirmed request wins")
        self.assertNotIn("conflict", updated["questions"])
        self.assertEqual(
            updated["failure_checks"]["conflict"]["decision"],
            "First confirmed request wins",
        )

    def test_budget_changes_delegated_comparison_without_disclosing_client(self):
        plan = self.preview(
            "--save",
            name="ClientSecret",
            goal="ClientSecret booking",
            platforms=["web", "ClientSecret Console"],
            autonomy="delegate",
            conversation_language="en",
            budget="low",
        )
        comparison = plan["technology"]
        self.assertIsNone(comparison["research_query"])
        self.assertEqual(comparison["unsupported"], ["ClientSecret Console"])
        self.assertNotIn("stack", plan["questions"])
        self.assertNotIn("stack", plan["answers"])
        self.assertEqual(len(comparison["alternatives"]), 2)
        for item in [comparison["recommendation"], *comparison["alternatives"]]:
            self.assertTrue(item["cost"])
            self.assertTrue(item["maintenance"])
        standard = self.preview(budget="standard", research="allowed")["technology"]
        self.assertNotEqual(standard["recommendation"], comparison["recommendation"])
        self.assertIn("web", standard["research_query"])
        self.assertNotIn("ClientSecret", standard["research_query"])
        self.assertIsNone(self.preview(stack="Python")["technology"])

    def test_wizard_shows_mobile_comparison_and_unsupported_platform(self):
        self.preview(
            "--save",
            mode="new",
            name="Demo",
            goal="Notes",
            users="Owner",
            platforms="mobile, console",
            languages="English",
            conversation_language="en",
            constraints="Prototype",
            acceptance="Save one note",
            offline="Read only",
            autonomy="delegate",
            budget="low",
        )
        session = subprocess.run(
            [*self.command, "--interview"],
            input=":q\n",
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("Flutter", session.stdout)
        self.assertIn("Unsupported", session.stdout)
        self.assertIn("console", session.stdout)
        self.assertIn("diagrams >", session.stdout)

    def test_undecided_legacy_stack_keeps_budget_open(self):
        plan = self.preview(stack="undecided", platforms="web", budget="unknown")
        self.assertIn("budget", plan["questions"])
        self.assertIsNone(plan["technology"]["recommendation"])
        self.assertNotIn("stack", plan["questions"])

    def test_questions_follow_experience_even_with_known_stack(self):
        common = dict(conversation_language="en", goal="payment API", stack="Python")
        plain = self.preview(experience="nontechnical", **common)["questions"]
        technical = self.preview(experience="technical", **common)["questions"]
        self.assertIn("confirmation", plain["failure"])
        self.assertIn("idempotency", technical["failure"])
        self.assertNotIn("stack", plain)

    def test_deferred_unknown_pack_rule_and_shared_shop_prompt(self):
        first = self.preview("--save", domain="commerce", goal="shop",
                             conversation_language="en", commerce_stock="unknown",
                             deferred=["commerce_stock"])
        self.assertIsNone(first["domain_pack"]["decisions"]["commerce_stock"])
        self.assertFalse({"stock", "commerce_stock"} & first["questions"].keys())
        resumed = self.preview(deferred=[])
        self.assertIn("commerce_stock", resumed["questions"])
        self.assertNotIn("stock", resumed["questions"])
        revision = self.preview("--plan", diagrams="none", name="Store",
                                commerce_stock="Reserve on payment")
        brief = (Path(revision["revision"]) / "brief.md").read_text()
        self.assertIn("Reserve on payment", brief)
        self.assertIn("concurrent orders", brief)
        changed = self.preview("--preview-plan", commerce_stock="Reserve at checkout")
        self.assertTrue(changed["impact"]["affected"])
