import hashlib
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import subscription
from subscription_runner import Host, Lease, SubscriptionRunner


# Real child processes with synthetic profiles and no network or credentials.
CLI = r'''#!/usr/bin/python3 -I
import json, os, sys, time
from pathlib import Path
host = Path(sys.argv[0]).name
profile = Path(os.environ["CODEX_HOME" if host == "codex" else "CLAUDE_CONFIG_DIR"])
mode = (profile / "mode").read_text()
assert "SECRET" not in os.environ and not os.listdir()
assert Path.home() != profile
if sys.argv[1:] == ["login", "status"]:
    print("API key" if mode == "api" else "Logged in using ChatGPT", file=sys.stderr)
    sys.exit()
if sys.argv[1:] == ["auth", "status", "--json"]:
    print(json.dumps(dict(loggedIn=True, authMethod="claude.ai", subscriptionType="pro",
                          apiProvider="thirdParty" if mode == "api" else "firstParty")))
    sys.exit()
(profile / "called").touch()
prompt = json.load(sys.stdin)
if prompt["task"]["id"] == "F-build":
    assert prompt["context"] == {"x":"original"} and prompt["tokens"] == 16
else:
    assert prompt["context"] == {"x":"before"} and prompt["skills"] == {"format":"text"}
    assert prompt["tokens"] == 18
assert "secret" not in json.dumps(prompt)
if mode == "wait":
    time.sleep(30)
if mode == "flood":
    sys.stderr.write("x" * 500000)
if mode == "error":
    sys.exit(2)
message = json.dumps(dict(files={"y" if mode == "escape" else "x":"after"}, evidence=[]))
usage = dict(input_tokens=8, output_tokens=2)
if host == "codex":
    assert "--skip-git-repo-check" in sys.argv and sys.argv[-1] == "-"
    print(json.dumps(dict(type="item.completed", item=dict(type="agent_message", text=message))))
    print(json.dumps(dict(type="turn.completed", usage=usage)))
else:
    assert sys.argv[sys.argv.index("--tools")+1] == ""
    usage["cache_read_input_tokens"] = 3
    print(json.dumps(dict(type="result", subtype="success", is_error=False, result=message, usage=usage)))
'''


def install_hosts(root, names=("codex", "claude")):
    hosts = {}
    for name in names:
        binary = root / name
        binary.write_text(CLI)
        binary.chmod(0o700)
        profile = root / (name + "-profile")
        profile.mkdir(mode=0o700)
        (profile / "mode").write_text("ok")
        hosts[name] = Host(binary, hashlib.sha256(binary.read_bytes()).hexdigest(),
                                profile, "synthetic")
    return hosts


class Broker:
    def __init__(self):
        self.changes = {}
        self.barrier = None
        self.valid = True
        self.spent = []

    def reserve(self, request):
        if self.barrier:
            self.barrier.wait(timeout=5)
        grant = Lease(request, request.host, "subscription", approved=True,
                      available=True, confirmed=True, bounded=True, isolated=True)
        return replace(grant, **self.changes)

    def consume(self, lease):
        self.spent.append(lease)
        return self.valid


class RunnerTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"SECRET": "private"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.hosts = install_hosts(root)
        self.broker = Broker()
        self.runner = SubscriptionRunner("b"*64, self.hosts, self.broker,
                                         timeout=2, output_limit=4096)

    def execute(self, host="codex", mode="ok"):
        (self.hosts[host].profile / "mode").write_text(mode)
        task = dict(id="build", objective="edit", feature="F", acceptance="AC",
                    constraints="local", artifacts=["diff"], tool=host, skills=["format"],
                    allowed_paths=["x"], token_ceiling=20, tokens_used=2)
        return subscription.execute(task, {"x": "before", "secret": "private"},
                                    {"format": "text", "secret": "private"},
                                    project_remaining=40, runner=self.runner)

    def test_parallel_subscriptions_are_scoped_and_metered(self):
        self.broker.barrier = Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(self.execute, self.hosts))
        self.assertEqual([r["tokens"] for r in results], [10, 13])
        for report in results:
            self.assertEqual(report["status"], "review")
            self.assertIn("+after", report["patch"])
        self.assertEqual({g.request.host for g in self.broker.spent}, set(self.hosts))

    def test_refuse_unverified_and_revoked_reservations(self):
        for field, value in (("isolated", False), ("approved", 1), ("bounded", False),
                             ("available", False), ("auth", "api"), ("identifier", ""),
                             ("confirmed", False), ("request", None)):
            self.broker.changes = {field: value}
            with self.subTest(field=field), self.assertRaises(PermissionError):
                self.execute()
        self.assertFalse(self.broker.spent)
        self.broker.changes = {}
        self.broker.valid = False
        self.assertEqual(self.execute(), {"status": "unknown", "tokens": 18})
        self.assertFalse((self.hosts["codex"].profile / "called").exists())

    def test_wrong_login_never_receives_task(self):
        for host, target in self.hosts.items():
            self.assertEqual(self.execute(host, "api"), {"status": "unknown", "tokens": 18})
            self.assertFalse((target.profile / "called").exists())

    def test_command_content_and_cap_are_bound_and_single_use(self):
        prompt = json.dumps(dict(task=dict(id="build"), tokens=18))
        command = subscription.COMMANDS["codex"]
        for args in ((command, prompt, 19), (command, prompt+" ", 18),
                     (subscription.COMMANDS["claude"], prompt, 18)):
            self.runner.reserve("codex", prompt, 18)
            with self.assertRaises(PermissionError):
                self.runner.run(*args)
            with self.assertRaises(PermissionError):
                self.runner.run(command, prompt, 18)
        self.runner.reserve("codex", prompt, 18)
        self.hosts["codex"].binary.write_text("changed")
        with self.assertRaises(PermissionError):
            self.runner.run(command, prompt, 18)
        self.assertFalse(self.broker.spent)

    def test_deny_scope_escape_and_hold_uncertain_usage(self):
        for host, count in (("claude", 13), ("codex", 10)):
            self.assertEqual(self.execute(host, "escape"),
                             {"status": "blocked", "tokens": count, "reason": "unknown_path"})
        for mode in ("flood", "error", "wait"):
            with self.subTest(mode=mode):
                self.assertEqual(self.execute(mode=mode), {"status": "unknown", "tokens": 18})
        self.assertEqual(len(self.broker.spent), 5)
