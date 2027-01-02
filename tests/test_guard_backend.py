"""Run the packaged guard as separate Linux processes with synthetic, offline inputs."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from socketserver import StreamRequestHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import guard_check
import host_cli
import runtime
import test_host_cli
from test_host_choices import result as host_result
from guard_backend import digest


class Deny(StreamRequestHandler):
    def handle(self):
        raw = self.rfile.readline()
        request = json.loads(raw)
        self.server.actions.append(request["action"])
        proof = dict(digest=digest(raw.rstrip(b"\n")), account="demo", auth="subscription",
                     confirmed=True, available=True, isolated=True, bounded=False)
        self.wfile.write(json.dumps(proof).encode() + b"\n")


class Meter(StreamRequestHandler):
    def handle(self):
        while raw := self.rfile.readline(16384):
            message = json.loads(raw)
            scope, action = message["scope"], message["action"]
            self.server.actions.append(action)
            if (scope["argv"][-2:] != ["--model", guard_check.MODEL]
                    or ("prompt" in message) != (action == "launch")):
                return
            reply = dict(digest=digest(raw.rstrip(b"\n")))
            if action == "inspect":
                reply.update(account="demo", auth="subscription", confirmed=True,
                             available=True, isolated=True, bounded=True)
            elif action == "permit":
                reply.update(allowed=True, ticket="x"*32, token_limit=self.server.limit)
            else:
                prompt = json.loads(json.loads(message["prompt"])["message"]["content"])
                if prompt["context"] != {"x": "original"} or message["ticket"] != "x"*32:
                    return
                answer = json.dumps({"files": {"x": "after"}, "evidence": []})
                reply.update(complete=True, tokens=10, stream=host_result("agy", answer))
            self.wfile.write(json.dumps(reply).encode() + b"\n")


class GuardBackendTests(unittest.TestCase):
    def test_coordinator_death_closes_gateway_during_permit(self):
        waiting, disconnected = threading.Event(), threading.Event()

        class Pause(StreamRequestHandler):
            def handle(self):
                raw = self.rfile.readline()
                proof = dict(digest=digest(raw.rstrip(b"\n")), account="demo", auth="subscription",
                             confirmed=True, available=True, isolated=True, bounded=True)
                self.wfile.write(json.dumps(proof).encode() + b"\n")
                if self.rfile.readline():
                    waiting.set()
                    self.connection.settimeout(4)
                    if self.rfile.read(1) == b"":
                        disconnected.set()

        with guard_check.fixture(self.root, Pause) as (guard, lease, server):
            grant = guard._call("permit", server.job)
            request = dict(protocol="agentc.guard.v1", action="launch", scope=server.job,
                           nonce="f"*32, ticket=grant["ticket"], prompt=guard_check.PROMPT,
                           timeout_seconds=10, output_limit=8192)
            script = """import os, subprocess, sys
os.environ["AGENTC_COORDINATOR_PID"] = str(os.getpid())
subprocess.run([sys.argv[1]], input=sys.stdin.buffer.read(), start_new_session=True)
"""
            with subprocess.Popen([sys.executable, "-c", script, str(self.root / "guard")],
                                  env=dict(AGENTC_GATEWAY_DIR=str(self.root / "gateway")),
                                  stdin=subprocess.PIPE) as coordinator:
                coordinator.stdin.write(json.dumps(request).encode())
                coordinator.stdin.close()
                try:
                    self.assertTrue(waiting.wait(4))
                finally:
                    coordinator.kill()
                self.assertTrue(disconnected.wait(1))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_cli_isolation_and_clean_billing_mode(self):
        env = dict(os.environ, GEMINI_API_BASE_URL="private", ANTHROPIC_API_KEY="private")

        def invoke(*args):
            raw = subprocess.check_output([ROOT / "agentc", *args, "--json"], env=env, text=True)
            self.assertNotIn("private", raw)
            return json.loads(raw)

        self.assertTrue(invoke("hosts", "status")["ambiguous_billing"])
        clean = invoke("--clean-billing", "hosts", "status")
        self.assertFalse(clean["ambiguous_billing"])
        self.assertFalse(clean["ready"])
        self.assertTrue(invoke("hosts", "status")["ambiguous_billing"])
        result = invoke("guard", "rehearse")
        self.assertEqual(result["state"], "passed")
        self.assertFalse(result["ready"])
        self.assertTrue(result["filesystem_denied"] and result["network_denied"])
        self.assertEqual(result["launches"], 1)

    def test_one_redemption_across_processes_and_no_sensitive_state(self):
        with guard_check.fixture(self.root) as (guard, lease, server):
            reply = guard._call("permit", server.job)
            params = dict(ticket=reply["ticket"], prompt=guard_check.PROMPT,
                          timeout_seconds=5, output_limit=8192)

            def launch(_):
                try:
                    return guard._call("launch", server.job, timeout=5, **params)["complete"]
                except OSError:
                    return False

            with ThreadPoolExecutor(2) as pool:
                self.assertCountEqual(pool.map(launch, range(2)), [True, False])
            self.assertEqual(server.actions.count("launch"), 1)
            self.assertFalse(guard.permit(lease))
            stored = (self.root / "gateway/tickets.db").read_bytes()
            for value in (params["ticket"], "demo.txt", "blue", str(lease.request.target.profile)):
                self.assertNotIn(value.encode(), stored)

    def test_scope_tampering_and_expiry_stop_before_provider(self):
        with guard_check.fixture(self.root) as (guard, lease, server):
            params = dict(ticket=guard._call("permit", server.job)["ticket"],
                          prompt=guard_check.PROMPT, timeout_seconds=5, output_limit=8192)
            for change in (dict(tokens=17), dict(revision="b"*64), dict(attempt=2),
                           dict(argv=["agy", "--model", "other"])):
                with self.assertRaises(OSError):
                    guard._call("launch", dict(server.job, **change), **params)
            with self.assertRaises(OSError):
                guard._call("launch", server.job, **dict(params, prompt="changed"))
            with closing(sqlite3.connect(self.root / "gateway/tickets.db")) as db, db:
                db.execute("UPDATE tickets SET expires=0")
            with self.assertRaises(OSError):
                guard._call("launch", server.job, **params)
            self.assertEqual(server.actions, ["inspect"])

    def test_changed_guarantees_withhold_prompt(self):
        with guard_check.fixture(self.root) as (guard, lease, server):
            self.assertTrue(guard.permit(lease))
            server.RequestHandlerClass = Deny
            with self.assertRaises(OSError):
                guard.launch(lease, guard_check.PROMPT.encode(), 5, 8192)
            self.assertEqual(server.actions, ["inspect", "inspect"])

    def test_reject_missing_provider_unsafe_directory_or_changed_host(self):
        with guard_check.fixture(self.root) as (guard, lease, server):
            def inspect():
                guard.inspect("agy", lease.request.target, 16, guard_check.MODEL)
            gateway = self.root / "gateway"
            gateway.chmod(0o755)
            with self.assertRaises(OSError):
                inspect()
            gateway.chmod(0o700)
            binary = lease.request.target.binary.read_bytes()
            lease.request.target.binary.chmod(0o700)
            lease.request.target.binary.write_text("changed")
            with self.assertRaises(OSError):
                inspect()
            lease.request.target.binary.write_bytes(binary)
            self.assertEqual(server.actions, [])
        with self.assertRaises(OSError):
            inspect()

    def test_wrong_reservation_limit_withholds_prompt_and_burns_ticket(self):
        with guard_check.fixture(self.root, Meter) as (guard, lease, server):
            server.limit = 17
            params = dict(ticket=guard._call("permit", server.job)["ticket"],
                          prompt=guard_check.PROMPT, timeout_seconds=5, output_limit=8192)
            with self.assertRaises(OSError):
                guard._call("launch", server.job, **params)
            server.limit = 16
            with self.assertRaises(OSError):
                guard._call("launch", server.job, **params)
            self.assertEqual(server.actions, ["inspect", "inspect", "permit"])

    def test_cli_run_and_resume_through_managed_guard(self):
        f = test_host_cli.HostCLI()
        self.addCleanup(f.doCleanups)
        f.setUp()
        with guard_check.fixture(self.root, Meter) as (guard, lease, server):
            server.limit = 16
            task = f.plan["tasks"][0]
            task["attempts"] = [dict(worker="agy", model=guard_check.MODEL, cost=16, review_cost=4)]
            task.update(tool="agy", model=guard_check.MODEL)
            f.args.manifest.write_text(json.dumps(f.plan))
            config = dict(hosts={"agy": asdict(lease.request.target)},
                          guard=dict(executable=self.root / "guard", sha256=guard._pin,
                                     gateway_dir=self.root / "gateway"))
            f.file.write_text(json.dumps(config, default=str))
            f.file.chmod(0o600)
            _, revision = runtime.revision_for(f.args.project, f.plan)
            broker = host_cli.configured(f.policy, f.args.project, "owner", f.plan, revision)
            broker.approve()
            first = test_host_cli.invoke("run", *f.options)
            self.assertEqual(first["state"], "review")
            self.assertEqual(first["budget"]["held"], 4)
            patch = first["tasks"]["F-build"]["sha256"]
            key = broker.status()["reservations"][0]["id"]
            self.assertTrue(broker.reviewed(key, "passed", 2, patch_sha256=patch))
            final = test_host_cli.invoke("resume", *f.options)
            self.assertEqual(final["state"], "passed")
            self.assertEqual(final["budget"], dict(spent=12, held=0, ceiling=40, available=28))
            self.assertEqual(server.actions.count("launch"), 1)
            self.assertEqual((f.args.project / "x").read_text(), "original")
            config["guard"]["gateway_dir"] = f.args.project
            f.file.write_text(json.dumps(config, default=str))
            test_host_cli.invoke("resume", *f.options, code=1)
