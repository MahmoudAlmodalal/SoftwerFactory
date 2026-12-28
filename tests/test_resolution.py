import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import resolver


class Resolution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.skill = self.home / ".agents/skills/ui"
        self.skill.mkdir(parents=True)
        (self.skill / "SKILL.md").write_text(
            "---\nname: ui\ndescription: UI\n---\nReview"
        )
        self.entry = {
            "id": "ui",
            "kind": "skill",
            "reason": "React",
            "responsibility": "design",
        }
        self.plan = {
            "stack": "React 19",
            "proposals": [self.entry],
            "alternatives": [],
            "gaps": [],
        }

    def test_one_choice_per_responsibility(self):
        self.plan["proposals"].extend(
            [
                dict(self.entry, id="second"),
                dict(self.entry, id="speed", responsibility="performance"),
            ]
        )
        result = resolver.resolve(self.plan, self.root, self.home)
        self.assertEqual([m["id"] for m in result["matches"]], ["ui", "speed"])
        self.assertEqual(result["matches"][0]["stack"], "React 19")
        self.assertEqual(result["alternatives"][0]["reason"], "React")
        self.assertEqual(result["alternatives"][0]["id"], "second")

    def test_local_search_precedes_opt_in_and_failure_opens_request(self):
        with patch("urllib.request.urlopen", side_effect=TimeoutError) as api:
            self.assertEqual(resolver.search("ui", self.home, True)["local"], ["ui"])
            resolver.search("django", self.home)
            api.assert_not_called()
            result = resolver.search("django", self.home, True)
            self.assertEqual(api.call_count, 1)
            self.assertEqual(result["request"]["gap"], "django")
            self.assertEqual(result["request"]["sources"], ["local", "github"])
            self.assertEqual(result["request"]["status"], "search-failed")

    def pin(self, capabilities=None):
        self.policy = self.home / ".config/agentc/approvals.json"
        commit = ("b" if hasattr(self, "source") else "a") * 40
        self.source = self.policy.parent / "sources" / commit / self.skill.name
        self.source.mkdir(parents=True, exist_ok=True)
        (self.skill / "LICENSE").write_text("SPDX-License-Identifier: MIT\n")
        (self.skill / "ref.md").write_text("original")
        (self.skill / "agentc.json").write_text(
            json.dumps({"stack": "React 19", "capabilities": capabilities or ["read"]})
        )
        for file in self.skill.iterdir():
            (self.source / file.name).write_bytes(file.read_bytes())
        self.rule = {
            "source": "local-mirror",
            "commit": commit,
            "responsibility": "design",
            "license": "MIT",
        }
        self.save()

    def save(self):
        self.policy.write_text(json.dumps({self.skill.name: self.rule}))

    def verify(self):
        return resolver.verify(self.root, self.home, self.skill.name, "React 19")

    def test_verify_isolated_source(self):
        self.pin()
        self.assertEqual(self.verify()["status"], "verified")
        with self.assertRaises(ValueError):
            resolver.verify(self.root, self.home, "ui", "React 18")
        self.rule["license"] = "UNKNOWN"
        self.save()
        with self.assertRaises(ValueError):
            self.verify()
        self.rule["license"] = "MIT"
        self.save()
        (self.skill / "ref.md").write_text("tampered")
        with self.assertRaises(ValueError):
            self.verify()

    def test_identical_trials_and_enforced_budget(self):
        self.pin()
        seen = []

        def run(case, skill, model, limit):
            seen.append((case.pop("input"), model, limit))
            return {"passed": bool(skill), "tokens": 3}

        report = resolver.compare(
            self.verify(), {"a": {"input": "review"}}, "fixture", 8, run
        )
        self.assertEqual(seen, [("review", "fixture", 8)] * 2)
        self.assertEqual(
            resolver.evaluate(report)["ranking"][0],
            {"id": "ui", "passed": 1, "tokens": 3},
        )
        report["variants"]["ui"]["a"]["tokens_per_case"] = 10
        with self.assertRaises(ValueError):
            resolver.evaluate(report)

    def attest(self, capability):
        self.pin([capability])
        self.rule["comparison"] = resolver.compare(
            self.verify(),
            {"a": "review"},
            "fixture",
            8,
            lambda case, skill, model, limit: {"passed": bool(skill), "tokens": 4},
        )
        self.save()

    def choice(self):
        return resolver.resolve(self.plan, self.root, self.home)["matches"][0]

    def test_attestation_review_depends_on_capabilities(self):
        for capability, risk in [
            ("read", "low"),
            ("write", "medium"),
            ("network", "high"),
        ]:
            self.attest(capability)
            self.assertEqual(self.choice()["risk"], risk)
            if risk != "low":
                self.assertEqual(self.choice()["status"], "needs-review")
                self.rule["approved"] = True
                self.save()
            self.assertEqual(self.choice()["status"], "eligible")
            self.rule["comparison"]["candidate"]["sha256"] = "0" * 64
            self.save()
            self.assertNotEqual(self.choice()["status"], "eligible")
            with self.assertRaises(ValueError):
                resolver.install(self.plan, self.root, self.home, ["ui"])

    def test_update_restores_content_and_lock_and_keeps_user_edits(self):
        self.attest("read")
        args = (self.plan, self.root, self.home, ["ui"])
        resolver.install(*args)
        lock = self.root / ".agentc/skills.lock"
        before = lock.read_bytes()
        alias = self.root / ".claude/skills/ui/SKILL.md"
        original = alias.read_bytes()
        (self.skill / "SKILL.md").write_bytes(original + b" revised")
        self.attest("read")
        with (
            patch("os.replace", side_effect=OSError("lock update failed")),
            self.assertRaises(OSError),
        ):
            resolver.install(*args, update=True)
        self.assertEqual(lock.read_bytes(), before)
        self.assertEqual(alias.read_bytes(), original)
        resolver.install(*args, update=True)
        self.assertEqual(alias.read_bytes(), original + b" revised")
        alias.write_text("local edit")
        with self.assertRaises(ValueError):
            resolver.install(*args, update=True)
        self.assertEqual(alias.read_text(), "local edit")

    def test_reapproved_old_mirror_rolls_both_hosts_back_after_an_update(self):
        self.attest("read")
        original_policy = self.policy.read_bytes()
        original = self.skill / "SKILL.md"
        initial = original.read_bytes()
        args = (self.plan, self.root, self.home, ["ui"])
        resolver.install(*args)
        lock = self.root / ".agentc/skills.lock"
        first_lock = lock.read_bytes()
        original.write_bytes(initial + b" revised")
        self.attest("read")
        resolver.install(*args, update=True)
        self.assertNotEqual(lock.read_bytes(), first_lock)
        original.write_bytes(initial)
        with self.assertRaises(ValueError):
            resolver.install(*args, update=True)
        self.policy.write_bytes(original_policy)
        resolver.install(*args, update=True)
        self.assertEqual(lock.read_bytes(), first_lock)
        self.assertEqual(resolver.active(self.plan, self.root, self.home), ["ui"])
        for host in (".agents", ".claude"):
            self.assertEqual((self.root / host / "skills/ui/SKILL.md").read_bytes(), initial)

    def test_no_activation_when_both_comparison_arms_omit_inputs(self):
        self.attest("read")
        for rows in self.rule["comparison"]["variants"].values():
            rows["a"].pop("case_sha256")
        self.save()
        self.assertEqual(self.choice()["status"], "rejected")

    def test_authored_candidate_is_isolated_until_verified_and_approved(self):
        name = "new-design"
        self.plan["proposals"] = [dict(self.entry, id=name)]
        result = resolver.author(
            self.root, self.home, name, "Design", "Review the layout"
        )
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(self.choice()["status"], "candidate")
        with self.assertRaises(ValueError):
            resolver.install(self.plan, self.root, self.home, [name])
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            resolver.author(self.home, self.home, "another", "Design", "Review")
        self.assertEqual(result["sha256"], self.choice()["sha256"])
        self.skill = self.home / ".config/agentc/candidates" / name
        self.attest("read")
        self.assertEqual(self.choice()["status"], "eligible")
        resolver.install(self.plan, self.root, self.home, [name])
        self.assertEqual(resolver.active(self.plan, self.root, self.home), [name])

    def test_activation_checks_both_hosts_and_current_approval(self):
        self.attest("read")
        args = self.plan, self.root, self.home
        self.assertEqual(resolver.active(*args), [])
        resolver.install(*args, ["ui"])
        self.assertEqual(resolver.active(*args), ["ui"])
        self.policy.unlink()
        self.assertEqual(resolver.active(*args), [])
        self.save()
        (self.root / ".claude/skills/ui/ref.md").write_text("edit")
        self.assertEqual(resolver.active(*args), [])
        self.assertEqual(self.choice()["installation"], "drift")

    def test_cheaper_failure_is_not_an_approval(self):
        self.attest("read")
        self.rule["comparison"]["variants"]["ui"]["a"] = {"passed": False, "tokens": 1}
        self.save()
        self.assertEqual(self.choice()["status"], "rejected")

    def test_tool_declaration_requires_explicit_review(self):
        (self.skill / "SKILL.md").write_text(
            "---\nname: ui\ndescription: Review\nallowed-tools: Bash\n---\nReview"
        )
        self.attest("read")
        self.assertEqual(self.choice()["risk"], "high")
        self.assertEqual(self.choice()["status"], "needs-review")

    def test_update_cannot_rewrite_existing_source_revision(self):
        self.attest("read")
        args = self.plan, self.root, self.home, ["ui"]
        resolver.install(*args)
        (self.skill / "ref.md").write_text("changed")
        (self.source / "ref.md").write_text("changed")
        self.rule["comparison"]["candidate"] = self.verify()
        self.save()
        with self.assertRaises(ValueError):
            resolver.install(*args, update=True)

    def test_client_package_cannot_supply_its_own_external_evidence(self):
        self.attest("read")
        moved = self.root / "ui"
        self.skill.rename(moved)
        self.skill.symlink_to(moved)
        self.assertEqual(self.choice()["status"], "invalid-package")
        with self.assertRaises(ValueError):
            resolver.install(self.plan, self.root, self.home, ["ui"])

    def test_interrupted_batch_leaves_no_active_copy(self):
        self.attest("read")
        other = self.skill.parent / "speed"
        other.mkdir()
        (other / "SKILL.md").write_text(
            "---\nname: speed\ndescription: Speed\n---\nReview"
        )
        self.plan["proposals"].append(
            dict(self.entry, id="speed", responsibility="performance")
        )
        args = self.plan, self.root, self.home
        match = resolver.resolve(*args)["matches"][1]
        rule = dict(
            match,
            source="fixture",
            commit="f" * 40,
            license="MIT",
            risk="low",
            tested=True,
        )
        self.policy.write_text(json.dumps({"ui": self.rule, "speed": rule}))
        with (
            patch("os.replace", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            resolver.install(*args, ["ui", "speed"])
        self.assertEqual(resolver.active(*args), [])
        for host in [".agents", ".claude"]:
            self.assertEqual(list((self.root / host / "skills").iterdir()), [])
        self.assertFalse((self.root / ".agentc/skills.lock").exists())
        resolver.install(*args, ["ui"])
        self.plan["proposals"] = [dict(self.entry, id="speed")]
        rule["responsibility"] = "design"
        self.policy.write_text(json.dumps({"ui": self.rule, "speed": rule}))
        with self.assertRaisesRegex(ValueError, "Responsibility"):
            resolver.install(*args, ["speed"])

    def test_recheck_task_pins_and_equal_case_content(self):
        self.attest("read")
        resolver.install(self.plan, self.root, self.home, ["ui"])
        result = resolver.resolve(self.plan, self.root, self.home)
        pins = resolver.task_pins(result, ["ui"])
        self.assertEqual(pins, {"ui": self.verify()["sha256"]})
        task = {"skills": ["ui"], "skill_pins": pins}
        resolver.check_task(self.plan, self.root, self.home, task)
        from runtime import ActiveSkills
        provider = ActiveSkills(self.plan, self.home)
        self.assertEqual(provider.read(self.root, task), {"ui": (self.skill / "SKILL.md").read_text()})
        self.rule["comparison"]["variants"]["ui"]["a"]["case_sha256"] = "changed"
        self.save()
        with self.assertRaises(PermissionError):
            resolver.check_task(self.plan, self.root, self.home, task)
        with self.assertRaises(PermissionError):
            provider.read(self.root, task)
