import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import managers


class RoutingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.plan = {"proposals": [{"kind": "MCP", "id": "github"}]}

    def configure(self, **entries):
        (self.home / ".claude.json").write_text(json.dumps({"mcpServers": entries}))

    def test_inventory_is_passive_and_redacted(self):
        self.configure(
            github={"command": sys.executable, "env_vars": ["ABSENT_TOKEN"]},
            other={
                "command": sys.executable,
                "disabled": True,
                "env": {"TOKEN": "private"},
            },
        )
        self.plan["proposals"].append({"kind": "MCP", "id": "other"})
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("subprocess.Popen") as launch,
        ):
            inventory = managers.integrations(self.plan, self.home)
            launch.assert_not_called()
        missing, disabled = inventory["servers"]
        self.assertEqual(missing["status"], "missing-credentials")
        self.assertEqual(disabled["status"], "disabled")
        for entry in (missing, disabled):
            self.assertTrue(entry["detected"] and entry["configured"])
            self.assertFalse(entry["connected"] or entry["authorized"])
        self.assertNotIn("private", json.dumps(inventory))

    def test_team_ranks_available_tools_and_respects_operator(self):
        for binary in ("claude", "codex", "gemini"):
            path = self.home / binary
            path.touch(mode=0o700)
        prefs = {
            "scores": {"claude": 95, "codex": 95, "gemini": 99},
            "costs": {"claude": 1, "codex": 3},
            "unavailable": ["gemini"],
        }
        plan = {"proposals": [{"kind": "skill", "id": "ui", "role": "Designer"}]}
        with patch.dict(os.environ, PATH=str(self.home)):
            team = managers.team(plan, prefs)
            self.assertEqual(team["ranked"], ["claude", "codex"])
            self.assertIn("Designer", [r["role"] for r in team["roles"]])
            override = managers.team(plan, dict(prefs, assign={"Developer": "codex"}))
            roles = {r["role"]: r for r in override["roles"]}
            self.assertEqual(roles["Developer"]["tool"], "codex")
            self.assertEqual(roles["Reviewer"]["tool"], "claude")
            solo = managers.team(plan, dict(prefs, allowed=["codex"]))
            roles = {r["role"]: r for r in solo["roles"]}
            self.assertEqual(roles["Reviewer"]["tool"], "codex")
            self.assertEqual(roles["Reviewer"]["session"], "independent")
            self.assertTrue(managers.team(plan, {"allowed": []})["blocked"])

    def server(self, body=None):
        path = self.home / "fixture"
        path.write_text(
            f"#!{sys.executable}\n"
            + (
                body
                or """
import json, sys
for line in sys.stdin:
    msg = json.loads(line)
    method = msg["method"]
    with open("calls", "a") as log:
        print(method, file=log)
    if "id" not in msg:
        continue
    result = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}, "resources": {}}}
              if method == "initialize" else {"tools": [{"description": "untrusted text"}]})
    print(json.dumps({"id": msg["id"], "result": result}), flush=True)
"""
            )
        )
        path.chmod(0o700)
        return str(path)

    def test_probe_only_reports_capabilities_and_times_out(self):
        self.configure(github={"command": self.server()})
        result = managers.probe("github", self.root, self.home)
        self.assertEqual(result["capabilities"], ["resources", "tools"])
        self.assertFalse(result["authorized"])
        self.assertNotIn("untrusted", json.dumps(result))
        self.assertEqual(
            (self.home / "calls").read_text().splitlines(),
            ["initialize", "notifications/initialized", "tools/list"],
        )
        self.server("import time; time.sleep(5)")
        with self.assertRaisesRegex(ValueError, "timeout"):
            managers.probe("github", self.root, self.home, timeout=0.05)

    def test_setup_requires_exact_preview_and_preserves_previous_on_failure(self):
        spec = {
            "name": "github",
            "command": self.server(),
            "env_vars": ["GH_TEST_TOKEN"],
        }
        with patch.dict(os.environ, GH_TEST_TOKEN="sensitive"):
            preview = managers.setup_mcp(spec, self.root, self.home)
            self.assertIsNone(preview["before"])
            self.assertEqual(preview["after"], spec)
            self.assertFalse((self.home / "calls").exists())
            with self.assertRaises(ValueError):
                managers.setup_mcp(
                    dict(spec, name="other"), self.root, self.home, preview["digest"]
                )
            result = managers.setup_mcp(spec, self.root, self.home, preview["digest"])
            self.assertTrue(result["connected"])
            self.assertFalse(result["authorized"])
            broken = dict(spec, command="/bin/false")
            change = managers.setup_mcp(broken, self.root, self.home)
            self.assertEqual(change["before"], spec)
            with self.assertRaises((ValueError, OSError)):
                managers.setup_mcp(broken, self.root, self.home, change["digest"])
            self.assertTrue(managers.probe("github", self.root, self.home)["connected"])
            self.assertFalse(list(self.root.iterdir()))
            for file in self.home.rglob("*"):
                if file.is_file():
                    self.assertNotIn("sensitive", file.read_text())
            self.assertNotIn("sensitive", json.dumps([preview, result, change]))
            self.assertFalse(
                managers.integrations(self.plan, self.home)["servers"][0]["configured"]
            )
            self.assertTrue(
                managers.integrations(self.plan, self.home, self.root)["servers"][0][
                    "configured"
                ]
            )

    def test_ticket_read_never_retries_denial_through_broader_connector(self):
        op = {"project": "demo", "task": "triage", "scope": "ticket:read"}
        base = {
            "project": "demo",
            "task": "triage",
            "authorized": True,
            "connected": True,
            "context_cost": 10,
            "reliability": 0.95,
            "scopes": ["ticket:read"],
        }
        candidates = [
            dict(
                base, id="broad", kind="MCP", scopes=["ticket:read", "ticket:write"], context_cost=1
            ),
            dict(base, id="local", kind="CLI", context_cost=20),
            dict(base, id="reader", kind="API"),
        ]
        calls = []

        def deny(connector, operation):
            calls.append((connector["id"], operation))
            raise PermissionError("Scope denied")

        with self.assertRaises(PermissionError):
            managers.dispatch(op, candidates, deny)
        self.assertEqual(calls, [("reader", op)])
        for mismatch in (
            {"project": "other"},
            {"task": "other"},
            {"authorized": False},
            {"scopes": ["ticket:write"]},
            {"connected": False},
        ):
            with self.assertRaises(PermissionError):
                managers.dispatch(op, [dict(candidates[-1], **mismatch)], deny)
        self.assertEqual(len(calls), 1)

    def test_dispatch_binds_exact_server_and_scoped_grant(self):
        op = {"project": "client", "task": "triage", "scope": "ticket:read"}
        server = dict(kind="MCP", project="client", task="triage", scopes=["ticket:read"],
                      connected=True, authorized=True, context_cost=5, reliability=1)
        candidates = [dict(server, id="other", project="unrelated", context_cost=1),
                      dict(server, id="client-server", secret="private")]
        selected = managers.dispatch(op, candidates, lambda connector, operation: connector)
        self.assertEqual(selected, {"id": "client-server", "kind": "MCP",
                                    "project": "client", "task": "triage", "scopes": ["ticket:read"]})
        candidates[0]["id"] = "client-server"
        with self.assertRaises(ValueError):
            managers.choose_connector(op, candidates)

    def test_cli_config_is_not_authorization(self):
        (self.home / "codex").touch(mode=0o700)
        (self.home / ".codex").mkdir()
        (self.home / ".codex/config.toml").write_text('token = "sensitive"')
        with (
            patch.dict(os.environ, PATH=str(self.home)),
            patch("subprocess.Popen") as launch,
        ):
            team = managers.team({"proposals": []}, {}, self.home)
            launch.assert_not_called()
        codex = team["readiness"]["codex"]
        self.assertTrue(codex["detected"] and codex["configured"])
        self.assertFalse(codex["connected"] or codex["authorized"])
        self.assertFalse(team["readiness"]["claude"]["detected"])
        self.assertNotIn("sensitive", json.dumps(team))

    def test_quota_fallback_retains_counters_and_requires_confirmed_subscription(self):
        task = {"tool": "codex", "token_ceiling": 100, "tokens_used": 65, "attempts": 2}
        proposal = {"ranked": ["codex", "gemini", "claude"]}
        active = {"auth": "subscription", "confirmed": True, "available": True}
        accounts = {
            "codex": active,
            "gemini": dict(active, auth="api-key"),
            "claude": active,
            "opencode": active,
        }
        moved = managers.fallback(task, proposal, accounts)
        self.assertEqual(moved["tool"], "claude")
        self.assertEqual(moved["tokens_remaining"], 35)
        self.assertEqual(moved["attempts"], 2)
        self.assertEqual(moved["tokens_used"], 65)
        self.assertEqual(moved["token_ceiling"], 100)
        with self.assertRaises(PermissionError):
            managers.fallback(moved, proposal, accounts)
        with self.assertRaises(PermissionError):
            managers.fallback(dict(task, tokens_used=100), proposal, accounts)
        for invalid in (
            {"confirmed": False},
            {"available": False},
            {"auth": "api-key"},
        ):
            with self.assertRaises(PermissionError):
                managers.fallback(
                    task, proposal, dict(accounts, claude=dict(active, **invalid))
                )

    def test_public_connector_choice_is_bound_and_redacted(self):
        import subprocess

        op = {"project": "client", "task": "read", "scope": "ticket:read"}
        row = {"id": "primary", "project": "client", "kind": "CLI", "task": "read",
               "scopes": ["ticket:read", "ticket:write"], "connected": True,
               "authorized": True, "context_cost": 10, "reliability": 1,
               "secret": "sensitive"}
        spec = self.home / "request.json"
        cmd = [sys.executable, "skills/agentc/scripts/agentc.py", "--choose-connector", str(spec)]
        spec.write_text(json.dumps({"operation": op, "candidates": [row]}))
        chosen = json.loads(subprocess.check_output(cmd))
        self.assertEqual(chosen, {"id": "primary", "kind": "CLI", "project": "client",
                                  "task": "read", "scopes": ["ticket:read"]})
        spec.write_text(json.dumps({"operation": op, "candidates": [row, row]}))
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
