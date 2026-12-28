"""Run a synthetic enforcing endpoint as a real child process without credentials."""

import hashlib
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from broker import LocalBroker
from guard import LocalGuard
from policy import Policy
import runtime
import test_dispatch
from test_subscription_runner import install_hosts


BACKEND = r'''#!/usr/bin/python3 -I
import hashlib, json, os, sys
from pathlib import Path
data = sys.stdin.buffer.read()
req = json.loads(data)
assert req["protocol"] == "agentc.guard.v1" and "SECRET" not in os.environ
assert not os.listdir() and sys.argv[1:] == []
action, scope = req["action"], req["scope"]
profile = Path(scope["profile"])
mode = (profile / "mode").read_text()
reply = dict(digest=hashlib.sha256(data).hexdigest())
if action == "inspect":
    assert "prompt" not in req
    reply.update(account=scope["account"], auth="subscription", confirmed=True,
                 available=True, bounded=mode!="cap", isolated=mode!="isolation")
elif action == "permit":
    assert "prompt" not in req
    reply.update(allowed=mode!="deny", ticket=scope["id"])
elif action == "launch":
    assert req["ticket"] == scope["id"]
    assert scope["prompt_sha256"] == hashlib.sha256(req["prompt"].encode()).hexdigest()
    prompt = json.loads(req["prompt"])
    assert prompt["tokens"] == scope["tokens"]
    assert prompt["task"]["id"] == scope["task"]
    assert prompt["context"] == {"x":"original"}
    assert scope["argv"][0] == scope["host"]
    message = json.dumps(dict(files={"x":"after"}, evidence=[]))
    usage = dict(input_tokens=8, output_tokens=2)
    if scope["host"] == "codex":
        stream = json.dumps(dict(type="item.completed", item=dict(type="agent_message", text=message)))
        stream += "\n" + json.dumps(dict(type="turn.completed", usage=usage))
    else:
        stream = json.dumps(dict(type="result", subtype="success", is_error=False,
                                 result=message, usage=usage))
    reply.update(stream=stream, complete=mode!="incomplete", tokens=9 if mode=="mismatch" else 10)
    if mode == "replay":
        reply["digest"] = "0"*64
else:
    raise ValueError
print(json.dumps(reply))
'''


def install_guard(root):
    launcher = Path(root).resolve() / "synthetic-launcher"
    launcher.write_text(BACKEND)
    launcher.chmod(0o700)
    return LocalGuard(launcher, hashlib.sha256(launcher.read_bytes()).hexdigest())


class GuardTests(unittest.TestCase):
    def setUp(self):
        fixture = test_dispatch.DispatchTest()
        self.addCleanup(fixture.doCleanups)
        self.args, _, revision = fixture.prepare()
        self.root = self.args.project.parent
        self.hosts = install_hosts(self.root)
        self.guard = install_guard(self.root)
        self.broker = LocalBroker(Policy(self.args.store, self.args.project), "owner",
                                  json.loads(self.args.manifest.read_text()), revision,
                                  self.hosts, self.guard)
        self.broker.approve()
        env = patch.dict(os.environ, {"SECRET":"private"}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def dispatch(self, mode, review=None):
        (self.hosts["codex"].profile / "mode").write_text(mode)
        with patch("subscription_runner._check_login", side_effect=AssertionError("direct CLI")):
            result = runtime.runtime(self.args, broker=self.broker, review=review)
        self.assertFalse(any((h.profile / "called").exists() for h in self.hosts.values()))
        return result

    def test_both_hosts_go_through_the_guard(self):
        first = self.dispatch("ok")
        self.assertEqual(first["used"], 14, first)
        self.args.action = "resume"
        second = self.dispatch("ok", lambda *_: "repair")
        self.assertEqual(second["used"], 28, second)
        self.assertEqual(second["tasks"]["F-build"]["status"], "review")

    def test_absent_guarantees_and_replaced_backend_fail_closed(self):
        for mode in ("cap", "isolation"):
            self.assertEqual(self.dispatch(mode)["status"], "blocked")
        (self.root / "synthetic-launcher").write_text("replaced")
        self.assertEqual(self.dispatch("ok")["status"], "blocked")
        self.assertEqual(self.broker.status()["reservations"], [])

    def test_replacing_backend_requires_new_approval(self):
        other = self.root / "another"
        other.mkdir()
        self.broker.guard = install_guard(other)
        self.assertEqual(self.dispatch("ok")["tasks"]["F-build"]["status"], "blocked")
        self.assertFalse(self.broker.status()["reservations"])

    def test_pinned_guard_requires_its_own_launch_boundary(self):
        self.guard.launch = None
        with self.assertRaises(PermissionError):
            self.broker.runner()

    def test_denial_never_launches(self):
        result = self.dispatch("deny")
        self.assertEqual(result["tasks"]["F-build"]["status"], "blocked")
        self.assertEqual(result["used"], 0)

    def test_unverified_usage_keeps_the_reservation(self):
        first = self.dispatch("mismatch")
        self.assertEqual(first["tasks"]["F-build"]["status"], "unknown")
        self.assertEqual(self.broker.status()["budget"]["held"], 20)

    def test_replayed_response_cannot_settle(self):
        self.assertEqual(self.dispatch("replay")["tasks"]["F-build"]["status"], "unknown")

    def test_guard_ticket_is_single_use(self):
        runner = self.broker.runner()
        prompt = json.dumps(dict(tokens=16, task=dict(id="F-build"), context=dict(x="original")))
        runner.reserve("codex", prompt, 16)
        lease = runner._local.lease
        self.assertTrue(self.broker.consume(lease))
        self.assertIn("turn.completed", self.guard.launch(lease, prompt.encode(), 3, 4096))
        with self.assertRaises(PermissionError):
            self.guard.launch(lease, prompt.encode(), 3, 4096)
