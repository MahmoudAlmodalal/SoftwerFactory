import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import studio_api
import studio_profiles as profiles


class Profiles(unittest.TestCase):
    def test_profile_then_project_then_stage_without_weakening_permissions(self):
        config = {
            "agents": {
                "dev": {
                    "id": "dev",
                    "role": "Developer",
                    "host": "codex",
                    "model": "base",
                    "permissions": {"write": "deny"},
                }
            },
            "agentOverrides": {
                "dev": {
                    "host": "claude",
                    "model": "local",
                    "permissions": {"write": "auto", "read": "each"},
                }
            },
        }
        node = {
            "id": "step",
            "kind": "agent",
            "agent": "dev",
            "model": "stage",
            "permissions": {"read": "auto"},
        }
        effective = profiles.resolve(config, node)
        self.assertEqual(effective["id"], "step")
        self.assertEqual(effective["role"], "Developer")
        self.assertEqual(effective["host"], "claude")
        self.assertEqual(effective["model"], "stage")
        self.assertEqual(
            effective["agentPermissions"], {"write": "deny", "read": "each"}
        )
        self.assertEqual(effective["permissions"], {"read": "auto"})
        self.assertNotIn("role", node)
        with self.assertRaisesRegex(ValueError, "agent"):
            profiles.resolve({}, node)

    def test_host_changes_do_not_inherit_another_hosts_model(self):
        config = {"agents": {"dev": {"host": "claude", "model": "sonnet"}}}
        node = {"agent": "dev", "kind": "agent"}
        self.assertEqual(profiles.resolve(config, node)["model"], "sonnet")
        self.assertNotIn("model", profiles.resolve(config, dict(node, host="codex")))
        config["agentOverrides"] = {"dev": {"host": "codex"}}
        self.assertNotIn("model", profiles.resolve(config, node))

    def test_prompt_variables_render_once_and_must_be_bound(self):
        config = {
            "agents": {"qa": {"promptId": "check", "variables": {"feature": "cart"}}},
            "prompts": {"check": {"prompt": "Test {{feature}} in {{ lang }}."}},
        }
        node = {"kind": "review", "agent": "qa", "variables": {"lang": "{{other}}"}}
        self.assertEqual(
            profiles.resolve(config, node)["prompt"], "Test cart in {{other}}."
        )
        self.assertEqual(
            profiles.resolve(config, dict(node, prompt="Inline"))["prompt"], "Inline"
        )
        with self.assertRaisesRegex(ValueError, "lang"):
            profiles.resolve(config, dict(node, variables={}))
        with self.assertRaisesRegex(ValueError, "prompt"):
            profiles.resolve(config, dict(node, promptId="missing"))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "project"
        self.root.mkdir()

    def request(self, action, **data):
        return profiles.request(self.root, self.home, "profile." + action, data)

    def test_agent_model_must_be_listed_for_the_selected_host(self):
        cache = self.home / ".codex/models_cache.json"
        cache.parent.mkdir()
        cache.write_text('{"models":[{"slug":"listed"}]}')
        agent = dict(id="dev", title="Dev", host="codex", model="listed")
        self.request("save", kind="agents", value=agent)
        cache.write_text('{"models":[{"slug":"replacement"}]}')
        with self.assertRaises(ValueError):
            self.request("save", kind="agents", value=agent)
        self.assertEqual(self.request("get", kind="agents", id="dev")["value"], agent)

    def test_agent_import_observes_host_model_requirements(self):
        agent = dict(id="dev", title="Dev", host="codex")
        self.request("save", kind="agents", value=agent)
        for host in ("agy", "opencode"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                self.request(
                    "import",
                    bundle=dict(schema=1, kind="agents", value=dict(agent, host=host)),
                )
        self.assertEqual(self.request("get", kind="agents", id="dev")["version"], 1)

    def test_library_shared_between_projects_restore_appends_a_new_version(self):
        v1 = {"id": "brief", "title": "Brief", "prompt": "Analyze"}
        current = dict(v1, prompt="Analyze {{topic}}")
        self.request("save", kind="prompts", value=v1)
        self.request("save", kind="prompts", value=current)
        self.root = self.home / "second"
        self.root.mkdir()
        self.assertEqual(
            self.request("get", kind="prompts", id="brief")["value"], current
        )
        restored = self.request("restore", kind="prompts", id="brief", version=1)
        self.assertEqual(
            restored, {"kind": "prompts", "id": "brief", "version": 3, "value": v1}
        )
        self.assertEqual(
            self.request("get", kind="prompts", id="brief", version=2)["value"], current
        )
        self.assertEqual(
            [v["version"] for v in self.request("list")["items"]], [3, 2, 1]
        )

    def test_export_import_reuses_declarations_only(self):
        for kind, extra in [
            ("agents", {"role": "QA", "fallback": ["other"]}),
            ("teams", {"agents": ["qa"]}),
            ("elements", {"kind": "approval"}),
        ]:
            item = dict(id="review", title="Review", **extra)
            self.request("save", kind=kind, value=item)
            bundle = self.request("export", kind=kind, id="review")
            self.assertEqual(bundle, {"schema": 1, "kind": kind, "value": item})
            self.assertEqual(self.request("import", bundle=bundle)["value"], item)
        for kind, extra in [
            ("agents", {"permissions": {"*": "always"}}),
            ("agents", {"fallback": "dev"}),
            ("agents", {"approved": True}),
            ("teams", {"agents": []}),
            ("prompts", {"prompt": ""}),
            ("elements", {"kind": "unknown"}),
        ]:
            with self.subTest(kind=kind, extra=extra), self.assertRaises(ValueError):
                item = dict(id="bad", title="Invalid", **extra)
                self.request(
                    "import", bundle={"schema": 1, "kind": kind, "value": item}
                )

    def test_pin_copies_team_members_prompts_and_fallbacks(self):
        team = {"id": "duo", "title": "Duo", "agents": ["dev"]}
        self.request("save", kind="teams", value=team)
        with self.assertRaisesRegex(ValueError, "dev"):
            self.request("pin", kind="teams", id="duo")
        self.request(
            "save",
            kind="agents",
            value={
                "id": "dev",
                "title": "Dev",
                "promptId": "todo",
                "fallback": ["backup"],
            },
        )
        self.request("save", kind="agents", value={"id": "backup", "title": "Backup"})
        self.request(
            "save",
            kind="prompts",
            value={"id": "todo", "title": "Todo", "prompt": "Initial"},
        )
        config = self.request("pin", kind="teams", id="duo")["profiles"]
        self.request(
            "save",
            kind="prompts",
            value={"id": "todo", "title": "Todo", "prompt": "Updated"},
        )
        self.assertEqual(set(config["agents"]), {"dev", "backup"})
        self.assertEqual(config["teams"]["duo"], dict(team, version=1))
        self.assertEqual(
            profiles.resolve(config, {"kind": "agent", "agent": "dev"})["prompt"],
            "Initial",
        )

    def test_workspace_pins_agents_used_in_reusable_group_elements(self):
        workspace = studio_api.Workspace(self.root, self.home)
        status = workspace.request("status", {})
        workspace.request(
            "profile.save", {"kind": "agents", "value": {"id": "qa", "title": "QA"}}
        )
        group = {
            "id": "checks",
            "title": "Checks",
            "kind": "group",
            "graph": {"nodes": [{"id": "read", "kind": "review", "agent": "qa"}]},
        }
        workspace.request("profile.save", {"kind": "elements", "value": group})
        pinned = workspace.request("profile.pin", {"kind": "elements", "id": "checks"})
        self.assertEqual(pinned["profiles"]["agents"]["qa"]["version"], 1)
        self.assertEqual(workspace.request("status", {}), status)

    def test_malformed_project_settings_cannot_bypass_profile_validation(self):
        node = {"kind": "agent", "agent": "dev"}
        for profile in [
            {"paths": "all"},
            {"variables": ["bad"]},
            {"fallback": "other"},
            {"tokens": -1},
            {"permissions": {"write": "bypass"}},
        ]:
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                profiles.resolve({"agents": {"dev": profile}}, node)
        with self.assertRaises(ValueError):
            profiles.resolve(
                {"agents": {"dev": {}}, "agentOverrides": {"dev": "invalid"}}, node
            )
