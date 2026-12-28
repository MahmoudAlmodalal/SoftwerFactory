import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from adopt import inspect_project


class Adoption(unittest.TestCase):
    def test_python_entry_point_and_dependency_survive_invalid_node_manifest(self):
        (self.root / "package.json").write_text("{sensitive")
        (self.root / "requirements.txt").write_text(
            "fastapi>=0.1\n--index-url sensitive"
        )
        (self.root / "main.py").write_text("raise RuntimeError('sensitive')")
        result = inspect_project(self.root)
        self.assertNotIn("sensitive", json.dumps(result))
        facts = {(e["kind"], e["value"], e["source"]) for e in result["evidence"]}
        self.assertIn(("technology", "FastAPI", "requirements.txt"), facts)
        self.assertIn(("entry_point", "Python candidate", "main.py"), facts)

    def test_ignores_nested_workspaces_and_symlinked_evidence(self):
        other = self.root / "other"
        other.mkdir()
        (other / "package.json").write_text("{}")
        (other / "openapi.json").touch()
        (other / "api").mkdir()
        (other / "api/schema.graphql").touch()
        (other / "adr").mkdir()
        (other / "adr/0001-decision.md").touch()
        (self.root / "package.json").symlink_to(other / "package.json")
        (self.root / "docs").symlink_to(other)
        for root in (self.root, self.root / "docs"):
            self.assertEqual(inspect_project(root)["evidence"], [])

    def test_conflicting_package_managers_are_cited_for_review(self):
        (self.root / "package.json").write_text('{"packageManager":"pnpm@9"}')
        (self.root / "package-lock.json").touch()
        (self.root / "AGENTS.md").write_text("Use yarn only. sensitive")
        result = inspect_project(self.root)
        self.assertNotIn("sensitive", json.dumps(result))
        self.assertEqual(
            {c["source"]: c["value"] for c in result["constraints"]},
            {"package.json": "pnpm", "package-lock.json": "npm", "AGENTS.md": "yarn"},
        )
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertCountEqual(
            result["conflicts"][0]["sources"],
            ["package.json", "package-lock.json", "AGENTS.md"],
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_inventory_cites_sources_without_copying_secrets_or_editing_files(self):
        files = {
            "package.json": '{"dependencies":{"react":"1","private":"sensitive"}}',
            "pyproject.toml": '[project]\nname = "legacy"',
            "openapi.yaml": "openapi: 3.0.0\npaths: {}",
            "docs/adr/0001-storage.md": "# Use PostgreSQL\n\nsensitive",
            ".env": "TOKEN=sensitive",
        }
        for name, contents in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents)
        result = inspect_project(self.root)
        self.assertNotIn("sensitive", json.dumps(result))
        facts = {(e["kind"], e["value"], e["source"]) for e in result["evidence"]}
        self.assertIn(("technology", "React", "package.json"), facts)
        self.assertIn(("technology", "Python", "pyproject.toml"), facts)
        self.assertIn(("interface", "OpenAPI", "openapi.yaml"), facts)
        self.assertIn(("decision", "PostgreSQL", "docs/adr/0001-storage.md"), facts)
        self.assertFalse(result["conflicts"])
        self.assertEqual(
            {
                str(p.relative_to(self.root)): p.read_text()
                for p in self.root.rglob("*")
                if p.is_file()
            },
            files,
        )
