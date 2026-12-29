"""No network, account, or installed host is used by these tests."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_host_cli
from test_subscription_runner import install_hosts
import host_probe
import subscription


AGY = "gemini-4-neon-low"
FREE = "opencode/mimo-v2.6-flash-free"
ROOT = Path(__file__).resolve().parents[1]


def result(host, message):
    if host == "agy":
        return '{"event":"init"}\n' + json.dumps(dict(event="result", result=dict(
            status="SUCCESS", num_turns=1, response=message,
            usage=dict(input_tokens=8, output_tokens=2, thinking_tokens=1, total_tokens=10))))
    return "\n".join(json.dumps(dict(type=kind, sessionID="s", part=part)) for kind, part in [
        ("step_start", {}), ("text", dict(text=message)),
        ("step_finish", dict(reason="stop", cost=0, tokens=dict(
            input=5, output=2, reasoning=1, cache=dict(read=1, write=1), total=10))),
    ])


class HostChoices(unittest.TestCase):
    def test_public_probe_uses_only_selected_tool_and_rejects_bad_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(HOME=tmp, PATH=tmp + ":/usr/bin:/bin")
            for host, model in (("agy", AGY), ("opencode", FREE)):
                path = Path(tmp) / host
                for valid in (True, False):
                    message = json.dumps(dict(files={"demo.txt": "blue\n"}, evidence=[]))
                    raw = result(host, message if valid else "{}")
                    path.write_text(f"""#!/usr/bin/python3
import os, sys
assert (os.getenv('HOME') == {tmp!r}) == {host == 'agy'}
assert 'demo.txt' in sys.stdin.read()
print({raw!r})
""")
                    path.chmod(0o700)
                    proc = subprocess.run([ROOT / "agentc", "hosts", "probe", "--json",
                                           "--agent", host + ":" + model], env=env, capture_output=True)
                    self.assertEqual(proc.returncode, 0 if valid else 1)
                    self.assertEqual(json.loads(proc.stdout)["state"], "passed" if valid else "blocked")

    def test_saved_project_selection_and_preview_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            def run(*args):
                return json.loads(subprocess.check_output(
                    [ROOT / "agentc", "--project", tmp, *args]))
            for name in ("agy", "opencode"):
                (Path(tmp) / name).touch(mode=0o700)
            with patch.dict(os.environ, PATH=tmp + ":/usr/bin:/bin"):
                run("--agent", "antigravity:" + AGY, "--agent", "opencode:" + FREE, "--save")
                other = run("--agent", "opencode:" + FREE, "--preview-plan")
                self.assertEqual(other["phase2"]["team"]["ranked"], ["opencode"])
                team = run("--preview-plan")["phase2"]["team"]
                self.assertEqual(team["ranked"], ["agy", "opencode"])
                self.assertEqual(team["models"], dict(agy=AGY, opencode=FREE))

    def test_live_probe_never_forwards_environment_or_project_data(self):
        def invoke(argv, cwd, env, data, *args, **kwargs):
            self.assertEqual(list(Path(cwd).iterdir()), [])
            self.assertNotIn("OPENAI_API_KEY", env)
            self.assertNotIn(b"private", data)
            self.assertNotIn("--auto", argv)
            return result("opencode", json.dumps(dict(files={"demo.txt": "blue\n"}, evidence=[])))
        with (patch.dict(os.environ, OPENAI_API_KEY="private"),
              patch("shutil.which", return_value="/fixture/opencode"),
              patch("host_probe._invoke", side_effect=invoke) as call):
            report = host_probe.probe("opencode", FREE)
            self.assertEqual(report["state"], "passed")
            self.assertIn("-red\n+blue\n", report["patch"])
            self.assertFalse(report["ready"])
            for model in ("opencode/paid", "elsewhere/free", None, "--auto"):
                with self.assertRaises(ValueError):
                    host_probe.probe("opencode", model)
            self.assertEqual(call.call_count, 1)
            call.side_effect = subprocess.CalledProcessError(
                1, "x", output=b'{"type":"error","error":{"type":"provider.free-limit"}}')
            self.assertEqual(host_probe.probe("opencode", FREE)["reason"], "exhausted")

    def test_refuse_unmeasured_or_multiple_steps(self):
        tool = '{"event":"step_update","step_update":{"step_type":"tool"}}\n'
        with self.assertRaises(ValueError):
            subscription._response("agy", result("agy", "hello").replace("\n", "\n" + tool))
        for host in ("agy", "opencode"):
            stream = result(host, "hello")
            self.assertEqual(subscription._response(host, stream), ("hello", 10))
            for bad in (stream + "\n" + stream, stream.replace('"total_tokens": 10', '"total_tokens": 0')
                        .replace('"cost": 0', '"cost": 1')):
                with self.assertRaises(ValueError):
                    subscription._response(host, bad)

    def test_select_then_guarded_dispatch_and_revoke_on_model_change(self):
        for host, model in (("agy", AGY), ("opencode", FREE)):
            with self.subTest(host=host), self.subTest(model=model):
                self.check_dispatch(host, model)

    def check_dispatch(self, host, model):
        f = test_host_cli.HostCLI()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.hosts = install_hosts(f.root, [host])
        before = f.args.manifest.read_bytes()
        out = f.root / "chosen.json"
        choose = ["hosts", "select", "--agent", host + ":" + model, "--task", "F-build",
                  "--manifest", f.args.manifest, "--output", out]
        self.assertEqual(test_host_cli.invoke(*choose)["reason"], "approval_required")
        self.assertEqual(f.args.manifest.read_bytes(), before)
        test_host_cli.invoke(*choose, code=1)
        f.plan = json.loads(out.read_text())
        self.assertEqual(len(f.plan["tasks"][0]["attempts"]), 1)
        stream = result(host, json.dumps(dict(files={"x": "after"}, evidence=[])))
        f.launcher.write_text(f'''#!/usr/bin/python3 -I
import hashlib, json, sys
data = sys.stdin.buffer.read()
request = json.loads(data)
scope = request["scope"]
assert scope["argv"][-2:] == ["--model", {model!r}]
reply = dict(digest=hashlib.sha256(data).hexdigest())
if request["action"] == "inspect":
    reply.update(account=scope["account"], auth={subscription.billing(host)!r},
                 confirmed=True, available=True, bounded=True, isolated=True)
elif request["action"] == "permit":
    reply.update(allowed=True, ticket=scope["id"])
else:
    prompt = json.loads(request["prompt"])
    if scope["host"] == "agy":
        prompt = json.loads(prompt["message"]["content"])
    assert prompt["context"] == {{"x": "original"}} and prompt["task"]["model"] == {model!r}
    reply.update(complete=True, stream={stream!r}, tokens=10)
print(json.dumps(reply))
''')
        f.configure()
        report = test_host_cli.invoke("run", *f.options)
        self.assertEqual(report["state"], "review")
        self.assertEqual(report["budget"]["spent"], 10)
        self.assertEqual((f.args.project / "x").read_text(), "original")
        f.plan["tasks"][0]["attempts"][0]["model"] = model.replace("low", "high").replace("mimo", "other")
        f.args.manifest.write_text(json.dumps(f.plan))
        test_host_cli.invoke("resume", *f.options, code=1)
        self.assertEqual(len(f.broker.status()["reservations"]), 1)
