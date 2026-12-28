import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import plugins


class Plugins(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "project"
        self.root.mkdir()

    def package(self, name="ui", **extra):
        path = self.base / name
        path.mkdir(exist_ok=True)
        manifest = {
            "id": name,
            "api": 1,
            "version": "1.0.0",
            "license": "Apache-2.0",
            "source": "local",
            "template_dependencies": {"app": ["vue"]},
        }
        manifest.update(extra)
        (path / "manifest.yaml").write_text(yaml.safe_dump(manifest))
        for file in [
            "skills/layout/SKILL.md",
            "agents/design.md",
            "tests/check.py",
            "workflows/review.md",
            "templates/app/index.html",
            "README.md",
        ]:
            (path / file).parent.mkdir(parents=True, exist_ok=True)
            (path / file).write_text("raise RuntimeError")
        return path

    def install(self, path, **kwargs):
        return plugins.install(
            self.root, path, plugins.inspect(path)["sha256"], **kwargs
        )

    def test_install_pin_update_rollback_and_remove(self):
        path = self.package()
        old = self.install(path)
        self.assertTrue((old / "agents/design.md").exists())
        new = self.install(self.package(version="1.0.1"), update=True)
        self.assertNotEqual(old, new)
        self.assertEqual(plugins.rollback(self.root, "ui"), old)
        (old / "README.md").write_text("client")
        (old / "local").write_text("client")
        plugins.remove(self.root, "ui")
        self.assertEqual((old / "README.md").read_text(), "client")
        self.assertEqual((old / "local").read_text(), "client")
        self.assertFalse((old / "tests/check.py").exists())
        self.assertFalse(new.exists())

    def test_validate_before_writes(self):
        for extra in [
            {"license": " "},
            {"api": 2},
            {"id": "../bad"},
            {"requires": {"ui": "1.0.0"}},
            {"requires": {"absent": "1.0.0"}},
        ]:
            with self.assertRaises(ValueError):
                self.install(self.package(**extra))
        path = self.package()
        digest = plugins.inspect(path)["sha256"]
        (path / "README.md").write_text("changed")
        with self.assertRaises(ValueError):
            plugins.install(self.root, path, digest)
        (path / "link").symlink_to(self.root)
        with self.assertRaises(ValueError):
            self.install(path)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cli_rejects_altered_rollback_target(self):
        def cli(*args):
            return subprocess.run(
                [sys.executable, plugins.__file__, "--root", self.root, *args],
                text=True,
                capture_output=True,
                check=False,
            )

        for command, version in [("install", "1.0.0"), ("update", "1.0.1")]:
            package = self.package(version=version)
            digest = json.loads(cli("inspect", package).stdout)["sha256"]
            result = cli(command, package, "--approve-sha256", digest)
            self.assertEqual(result.returncode, 0, result.stderr)
            if command == "install":
                first = Path(json.loads(result.stdout))
        lock = self.root / ".agentc/plugins.lock"
        before = lock.read_bytes()
        (first / "README.md").write_text("edited")
        self.assertIn("altered plugin", cli("rollback", "ui").stderr)
        self.assertEqual(lock.read_bytes(), before)

    def test_scenarios_are_specific_and_isolated(self):
        for domain, phrase in {
            "healthcare": "synthetic data",
            "finance": "own expense",
            "hr": "assigned manager",
            "logistics": "one notification",
            "hospitality": "cancellation policy",
            "commerce": "last item",
            "manufacturing": "reinspection",
            "real-estate": "without changing",
            "entertainment": "restore",
            "education": "deadline",
        }.items():
            answers = {"domain": domain, "conversation_language": "en"}
            pack = plugins.domain_pack(answers)
            self.assertIn(phrase, pack["acceptance"][0])
            self.assertTrue(
                all(
                    k.startswith(domain.replace("-", "_") + "_")
                    for k in pack["questions"]
                )
            )
            pack["acceptance"].clear()
            self.assertTrue(plugins.domain_pack(answers)["acceptance"])
        with self.assertRaises(ValueError):
            plugins.domain_questions({"domain": "../unknown"})

    def test_dependencies_and_conflicts(self):
        ui = self.install(self.package())
        second = self.package("theme", requires={"ui": "1.0.0"})
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.install(second)
        for folder in ["skills", "agents", "workflows"]:
            (second / folder).rename(self.base / folder)
        self.install(second)
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.install(
                self.package(version="1.1.0", requires={"theme": "1.0.0"}), update=True
            )
        with self.assertRaises(ValueError):
            plugins.remove(self.root, "ui")
        plugins.remove(self.root, "theme")
        self.assertTrue(ui.is_dir())

    def test_template_preview_is_read_only(self):
        path = self.package()
        self.assertEqual(plugins.preview(self.root, [])["files"], [])
        (self.root / "index.html").write_text("client")
        result = plugins.preview(
            self.root,
            [path / "templates/app", self.package("second") / "templates/app"],
        )
        self.assertEqual(result["conflicts"], ["index.html"])
        self.assertEqual(result["requires_approval"], ["vue"])
        self.assertEqual((self.root / "index.html").read_text(), "client")
        self.assertFalse((self.root / ".agentc").exists())

    def test_opt_in_domains(self):
        self.assertEqual(plugins.domain_questions({}), {})
        for domain in [
            "education",
            "healthcare",
            "commerce",
            "finance",
            "logistics",
            "hospitality",
            "real-estate",
            "hr",
            "manufacturing",
            "entertainment",
        ]:
            ar = plugins.domain_pack({"domain": domain})
            en = plugins.domain_pack({"domain": domain, "conversation_language": "en"})
            for key in ["questions", "vocabulary", "acceptance"]:
                self.assertTrue(ar[key])
                self.assertNotEqual(ar[key], en[key])
            self.assertEqual(set(ar["questions"]), set(en["questions"]))
            self.assertTrue(set(ar["questions"]) <= plugins.DOMAIN_FIELDS)
            self.assertEqual(
                plugins.domain_questions({"domain": domain}), ar["questions"]
            )
            self.install(plugins.PACKS / domain)
        edu = plugins.domain_pack({"domain": "education"})
        self.assertNotEqual(
            edu["platforms"]["web"]["skill"], edu["platforms"]["mobile"]["skill"]
        )

    def test_interview_domain_questions(self):
        result = subprocess.run(
            [
                sys.executable,
                Path(plugins.__file__).with_name("agentc.py"),
                "--project",
                self.root,
                "--input",
                "-",
            ],
            input=json.dumps(
                {
                    "domain": "healthcare",
                    "conversation_language": "en",
                    "healthcare_access": "Approved fields only",
                }
            ),
            text=True,
            capture_output=True,
            check=True,
        )
        plan = json.loads(result.stdout)
        self.assertIn("privacy", plan["questions"]["healthcare_privacy"])
        self.assertNotIn("healthcare_access", plan["questions"])
        self.assertTrue(plan["domain_pack"]["expert_review"])

    def test_pinned_composition(self):
        ui = self.install(self.package())
        theme = self.package("theme")
        for folder in ["skills", "agents", "workflows"]:
            (theme / folder).rename(self.base / folder)
        (theme / "templates/app/index.html").rename(theme / "templates/app/style.css")
        self.install(theme)
        items = ["ui/app", "theme/app"]
        self.assertEqual(plugins.compose(self.root, [])["files"], [])
        self.assertEqual(plugins.active_components(self.root)["ui"]["components"]["skills"], ["layout"])
        proposal = plugins.compose(self.root, items)
        self.assertFalse(proposal["applied"])
        with self.assertRaisesRegex(ValueError, "dependencies"):
            plugins.compose(self.root, items, approved=proposal["sha256"])
        self.assertFalse((self.root / "index.html").exists())
        with self.assertRaises(ValueError):
            plugins.compose(self.root, items[:1], approved=proposal["sha256"], dependencies=["vue"])
        result = plugins.compose(self.root, items, approved=proposal["sha256"], dependencies=["vue"])
        self.assertTrue(result["applied"])
        self.assertEqual(result["files"], ["index.html", "style.css"])
        self.assertEqual((self.root / "style.css").read_text(), "raise RuntimeError")
        with self.assertRaisesRegex(ValueError, "conflicting"):
            plugins.compose(self.root, items, approved=proposal["sha256"], dependencies=["vue"])
        (ui / "templates/app/index.html").write_text("changed")
        with self.assertRaisesRegex(ValueError, "altered"):
            plugins.compose(self.root, items)

    def test_template_protected_settings_and_aliases(self):
        path = self.package()
        (path / "templates/app/.git").mkdir()
        (path / "templates/app/.git/config").write_text("alter")
        self.install(path)
        with self.assertRaisesRegex(ValueError, "protected"):
            plugins.compose(self.root, ["ui/app"])
        plugins.remove(self.root, "ui")
        (path / "templates/app/.git").rename(path / "templates/app/sub")
        self.install(path)
        (self.root / "sub").symlink_to(self.base)
        with self.assertRaisesRegex(ValueError, "symlink"):
            plugins.compose(self.root, ["ui/app"])

    def test_installed_contract_for_each_domain(self):
        for folder in sorted(plugins.PACKS.glob("*/manifest.yaml")):
            name = folder.parent.name
            with self.subTest(name=name):
                self.install(folder.parent)
                result = plugins.platform_contract(self.root, name)
                self.assertEqual(result["support"], "planning")
                self.assertTrue(result["acceptance"])
                if name == "education":
                    web, mobile = (result["platforms"][k] for k in ("web", "mobile"))
                    self.assertNotEqual(web["check"], mobile["check"])
                    self.assertNotEqual(web["skill"], mobile["skill"])
                plugins.remove(self.root, name)
                with self.assertRaises(ValueError):
                    plugins.platform_contract(self.root, name)
