import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup_agentc.py"


class Setup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "Client space"
        self.project.mkdir()
        self.hosts = [
            self.project / name / "skills/agentc" for name in (".agents", ".claude")
        ]

    def invoke(self, *args, script=SETUP, success=True):
        env = dict(
            os.environ,
            PATH="",
            HOME=str(self.project.parent),
            AGENTC_CHROMIUM="secret-token",
        )
        result = subprocess.run(
            [sys.executable, "-B", str(script), "--project", str(self.project), *args],
            env=env,
            cwd=self.project,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr + result.stdout)
        self.assertNotIn("secret-token", result.stdout + result.stderr)
        return result.stdout

    def test_preview_and_doctor_leave_no_files(self):
        preview = json.loads(self.invoke())
        self.assertEqual(
            preview["links"], [".agents/skills/agentc", ".claude/skills/agentc"]
        )
        self.assertFalse(preview["optional"]["node"])
        self.assertFalse(preview["optional"]["chromium"])
        self.assertEqual(preview["changes"]["create_links"], preview["links"])
        self.assertIn("skills/agentc/SKILL.md", preview["changes"]["write_snapshot"])
        self.assertIn("receipt.json", preview["changes"]["write_snapshot"])
        self.assertIn("PyYAML", self.invoke("doctor", success=False))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_preview_detects_file_instead_of_host_directory_before_staging(self):
        occupied = self.project / ".claude"
        occupied.write_text("secret-token")
        for flags in ([], ["--apply"]):
            report = json.loads(self.invoke(*flags, success=False))
            self.assertFalse(report["required"]["directories"])
            self.assertEqual(report["changes"], {})
            self.assertEqual(list(self.project.iterdir()), [occupied])
        self.assertEqual(occupied.read_text(), "secret-token")

    def test_uninstall_preview_accounts_for_edits_and_replaced_links(self):
        self.invoke("--apply")
        for action in ("doctor", "install", "upgrade"):
            self.assertEqual(json.loads(self.invoke(action))["changes"], {})
        first, second = self.hosts
        skill = first.resolve() / "SKILL.md"
        skill.write_text("secret-token")
        second.unlink()
        second.write_text("secret-token")
        preview = json.loads(self.invoke("uninstall"))["changes"]
        self.assertEqual(preview["remove_links"], [".agents/skills/agentc"])
        self.assertNotIn("skills/agentc/SKILL.md", preview["remove_from_active"])
        self.assertIn("receipt.json", preview["remove_from_active"])
        self.assertTrue(first.is_symlink())
        self.assertEqual(json.loads(self.invoke("uninstall", "--apply"))["changes"], preview)
        self.assertEqual(skill.read_text(), "secret-token")
        self.assertEqual(second.read_text(), "secret-token")

    def test_reinstall_preserves_untracked_content_at_previous_version(self):
        self.invoke("--apply")
        original = self.hosts[0].resolve()
        extra = original / "notes"
        extra.write_text("owned by client")
        self.invoke("uninstall", "--apply")
        self.invoke("--apply")
        self.invoke("doctor")
        self.assertEqual(extra.read_text(), "owned by client")
        self.assertFalse((self.hosts[0] / "notes").exists())

    def test_extra_runtime_content_blocks_doctor_and_upgrade(self):
        self.invoke("--apply")
        snapshot = self.hosts[0].resolve().parents[1]
        for name in ("skills/agentc/scripts/yaml.py", "packs/addition/manifest.yaml"):
            with self.subTest(name=name):
                extra = snapshot / name
                extra.parent.mkdir(parents=True, exist_ok=True)
                extra.write_text("local changes")
                report = json.loads(self.invoke("doctor", success=False))
                self.assertFalse(report["matches_source"])
                self.assertTrue(report["modified"])
                self.invoke("upgrade", "--apply", success=False)
                self.assertEqual(extra.read_text(), "local changes")
                extra.unlink()

    def test_modified_receipt_cannot_authorize_changes(self):
        self.invoke("--apply")
        snapshot = self.hosts[0].resolve().parents[1]
        receipt = snapshot / "receipt.json"
        receipt.write_bytes(receipt.read_bytes() + b" ")
        self.invoke("doctor", success=False)
        self.invoke("upgrade", "--apply", success=False)
        self.invoke("uninstall", "--apply", success=False)
        self.assertTrue((self.hosts[0] / "SKILL.md").is_file())

    def test_shared_snapshot_can_resume_across_hosts_without_renderer(self):
        self.invoke("install", "--apply")
        self.invoke("doctor")
        first, second = self.hosts
        self.assertTrue(first.samefile(second))
        self.assertTrue(first.resolve().is_relative_to(self.project))
        self.invoke(
            "--input",
            str(ROOT / "examples/clinic.json"),
            "--save",
            script=first / "scripts/agentc.py",
        )
        self.invoke(
            "--diagrams", "context", "--generate", script=second / "scripts/agentc.py"
        )
        discovery = self.project / ".agentc/discovery"
        self.assertTrue(list(discovery.glob("revision-*/diagrams/context.mmd")))
        self.assertFalse(list(discovery.glob("revision-*/index.html")))

    def test_standard_host_invocation_keeps_checked_snapshot_clean(self):
        self.invoke("--apply")
        env = dict(os.environ, HOME=str(self.project.parent), PATH="")
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        for link in self.hosts:
            subprocess.check_output(
                [sys.executable, link / "scripts/agentc.py", "--project", self.project],
                env=env, cwd=self.project,
            )
            self.assertFalse((link / "scripts/__pycache__").exists())
            self.assertTrue(json.loads(self.invoke("doctor"))["matches_source"])

    def test_upgrade_interruption_and_uninstall(self):
        import shutil

        self.invoke("--apply")
        first, second = self.hosts
        original = first.resolve()
        source = self.project.parent / "next"
        shutil.copytree(original.parents[1], source)
        newer = source / "setup_agentc.py"
        shutil.copyfile(SETUP, newer)
        (source / "skills/agentc/SKILL.md").write_text("updated")
        fault = source / "interrupted.py"
        fault.write_text(
            "import sys, runpy\n"
            "def interrupt(event, args):\n"
            "    if event == 'os.rename' and str(args[1]).endswith('/current'):\n"
            "        raise OSError('interrupted')\n"
            "sys.addaudithook(interrupt)\n"
            "runpy.run_path('" + str(newer) + "', run_name='__main__')\n"
        )
        self.invoke("upgrade", "--apply", script=fault, success=False)
        self.assertEqual(first.resolve(), original)
        self.invoke("doctor")
        self.invoke("upgrade", "--apply", script=newer)
        self.assertEqual((second / "SKILL.md").read_text(), "updated")
        self.assertTrue(first.samefile(second))
        saved = first.resolve() / "SKILL.md"
        saved.write_text("my edits")
        settings = self.project / ".claude/settings.json"
        settings.write_text("{}")
        second.unlink()
        second.write_text("mine")
        self.invoke("uninstall", "--apply")
        self.assertFalse(first.is_symlink())
        self.assertEqual(saved.read_text(), "my edits")
        self.assertEqual(settings.read_text(), "{}")
        self.assertEqual(second.read_text(), "mine")

    def test_adopt_one_host_and_remove_without_settings_or_global_changes(self):
        settings = self.project / ".claude"
        settings.symlink_to(self.project.parent)
        self.invoke("--apply", success=False)
        self.assertFalse((self.project / ".agentc").exists())
        (self.project / "package.json").write_text('{"dependencies":{"react":"18"}}')
        self.invoke("--host", "codex", "--apply")
        entry = self.hosts[0] / "scripts/agentc.py"
        adopted = json.loads(
            self.invoke("--request", "adopt existing", "--save", script=entry)
        )
        self.assertEqual(adopted["answers"]["mode"], "existing")
        self.assertIn("React", json.dumps(adopted["observed"]))
        self.invoke("uninstall", "--host", "codex", "--apply")
        self.assertTrue((self.project / ".agentc/discovery/answers.json").is_file())
        self.assertFalse(list((self.project / ".agentc").glob("setup-*")))
        self.assertFalse((self.project.parent / "skills").exists())

    def test_missing_module_blocks_install(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-S",
                str(SETUP),
                "--project",
                str(self.project),
                "--apply",
            ],
            env={"PATH": "", "HOME": str(self.project.parent)},
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertFalse(json.loads(result.stdout)["required"]["PyYAML"])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.project.iterdir()), [])
