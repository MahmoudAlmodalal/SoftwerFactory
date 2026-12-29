import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import studio_api
import studio_elements


class Connectors(unittest.TestCase):
    def test_project_symlinks_cannot_supply_executables(self):
        alias = self.root / "cli"
        alias.symlink_to("/usr/bin/true")
        with self.assertRaises(ValueError):
            self.request(
                "preview",
                **dict(self.create, entry={"kind": "cli", "argv": [str(alias)]}),
            )
        config = self.home / ".claude.json"
        config.touch(mode=0o600)
        config.write_text(
            json.dumps({"mcpServers": {"project": {"command": str(alias)}}})
        )
        self.assertEqual(self.request("list")["servers"], [])

    def test_only_fixed_credential_free_targets(self):
        api = {"kind": "api", "url": "https://example.invalid/events", "method": "POST"}
        for entry in [
            dict(api, method="PATCH"),
            dict(api, headers={"Authorization": "secret"}),
            *(
                dict(api, url=url)
                for url in [
                    "http://example.invalid",
                    "https://:pw@example.invalid",
                    "https://example.invalid?token=secret",
                    "https://example.invalid#x",
                    "https://example.invalid:bad",
                ]
            ),
            *(
                {"kind": "cli", "argv": a}
                for a in [
                    ["true"],
                    [str(self.root / "true")],
                    ["/usr/bin/true", "--token=secret"],
                ]
            ),
        ]:
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.request("preview", **dict(self.create, entry=entry))
        result = self.commit(**dict(self.create, entry=api))
        self.assertNotIn(api["url"], json.dumps(result))
        self.commit(op="edit", name="lint", entry=dict(api, method="GET"))
        self.assertEqual(
            studio_elements.connector(
                self.root, self.home, {"connector": "lint", "kind": "api"}
            )[1]["method"],
            "GET",
        )

    def test_mcp_comes_only_from_pinned_operator_settings(self):
        config = self.home / ".claude.json"
        config.touch(mode=0o600)
        row = {"command": "/usr/bin/true", "args": ["--stdio"]}
        settings = {
            "local": row,
            "off": dict(row, disabled=True),
            "private": dict(row, env={"TOKEN": "secret-value"}),
            "project": dict(row, args=[str(self.root / "tool.py")]),
        }
        config.write_text(json.dumps({"mcpServers": settings}))
        result = self.request("list")
        self.assertEqual(result["servers"], ["local"])
        self.assertNotIn("secret-value", json.dumps(result))
        entry = {"kind": "mcp", "server": "local", "tool": "inspect"}
        for bad in [
            dict(entry, argv=["/usr/bin/false"]),
            dict(entry, server="unknown"),
            dict(entry, server="private"),
        ]:
            with self.assertRaises(ValueError):
                self.request("preview", **dict(self.create, entry=bad))
        proposal = dict(self.create, entry=entry)
        preview = self.request("preview", **proposal)
        row["args"] = []
        config.write_text(json.dumps({"mcpServers": settings}))
        with self.assertRaises(ValueError):
            self.request("confirm", digest=preview["digest"], **proposal)
        result = self.commit(**proposal)
        node = {"kind": "mcp", "connector": "lint"}
        pin, registered = studio_elements.connector(self.root, self.home, node)
        self.assertEqual(pin, result["connectors"][0]["pin"])
        self.assertEqual(registered["argv"], ["/usr/bin/true"])
        config.unlink()
        with self.assertRaises(ValueError):
            studio_elements.connector(self.root, self.home, node)

    def test_no_project_or_untrusted_registry_authority(self):
        with self.assertRaises(ValueError):
            studio_api.Workspace(self.home, self.home).request(
                "connectors.preview", self.create
            )
        (self.home / ".config").symlink_to(self.root)
        with self.assertRaises(ValueError):
            self.request("preview", **self.create)
        (self.home / ".config").unlink()
        self.prepare()
        self.registry.write_text("{}")
        self.registry.chmod(0o666)
        with self.assertRaises(ValueError):
            self.request("list")
        self.registry.chmod(0o600)
        (self.root / "shadow").hardlink_to(self.registry)
        with self.assertRaises(ValueError):
            self.request("preview", **self.create)
        (self.root / "shadow").unlink()
        self.registry.parent.chmod(0o777)
        with self.assertRaises(ValueError):
            self.request("list")

    def test_exact_confirmation_preserves_unrelated_entries_and_hides_their_values(
        self,
    ):
        self.prepare()
        other = {"legacy": {"kind": "cli", "argv": ["/usr/bin/echo", "secret-value"]}}
        self.registry.write_text(json.dumps(other))
        draft = self.request("preview", **self.create)
        self.assertNotIn("secret-value", json.dumps(draft))
        confirm = dict(self.create, digest=draft["digest"])
        with self.assertRaises(ValueError):
            self.request("confirm", **dict(confirm, name="different"))
        with self.assertRaises(ValueError):
            self.request(
                "confirm",
                **dict(confirm, entry={"kind": "cli", "argv": ["/usr/bin/false"]}),
            )
        self.registry.write_text(json.dumps(other, indent=2))
        with self.assertRaises(ValueError):
            self.request("confirm", **confirm)
        self.assertNotIn("secret-value", json.dumps(self.request("list")))
        self.commit(**self.create)
        self.commit(
            op="edit", name="lint", entry={"kind": "cli", "argv": ["/usr/bin/false"]}
        )
        self.assertEqual(
            json.loads(self.registry.read_text())["lint"]["argv"], ["/usr/bin/false"]
        )
        self.commit(op="delete", name="lint")
        self.assertEqual(json.loads(self.registry.read_text()), other)

    def commit(self, **proposal):
        digest = self.request("preview", **proposal)["digest"]
        return self.request("confirm", **proposal, digest=digest)

    def prepare(self):
        (self.home / ".config").mkdir(mode=0o700)
        self.registry.parent.mkdir(mode=0o700)
        self.registry.touch(mode=0o600)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.registry = self.home / ".config/agentc/connectors.json"
        self.create = {
            "op": "create",
            "name": "lint",
            "entry": {"kind": "cli", "argv": ["/usr/bin/true"]},
        }

    def request(self, action, **data):
        return studio_api.Workspace(self.root, self.home).request(
            "connectors." + action, data
        )

    def test_preview_and_confirm_a_fixed_cli_for_later_approval(self):
        preview = self.request("preview", **self.create)
        self.assertFalse(self.registry.exists())
        result = self.request("confirm", digest=preview["digest"], **self.create)
        pin, entry = studio_elements.connector(
            self.root, self.home, {"connector": "lint", "kind": "cli"}
        )
        self.assertEqual(entry, self.create["entry"])
        self.assertEqual(
            result["connectors"], [{"name": "lint", "kind": "cli", "pin": pin}]
        )
        self.assertEqual(self.registry.stat().st_mode & 0o777, 0o600)
        self.assertFalse(list(self.root.iterdir()))
