"""Exercise the packaged guard with one fixed, credential-free, offline worker."""

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import secrets
from socketserver import StreamRequestHandler, UnixStreamServer
import tempfile
import threading

import guard_backend
import isolation
from guard import LocalGuard, _job
from subscription import proposal, wire_prompt, _response
from subscription_runner import Host, Lease, Request


MODEL = "gemini-rehearsal"
PROMPT = wire_prompt("agy", json.dumps({"task": {"id": "Demo", "model": MODEL},
                                       "context": {"demo.txt": "red\n"}, "tokens": 16}))
WORKER = """import json, socket, sys
from pathlib import Path
try:
    Path(sys.argv[1]).read_bytes()
# Landlock denies reads, while bubblewrap hides the external marker.
except (PermissionError, FileNotFoundError):
    pass
else:
    sys.exit(1)
try:
    socket.socket()
except PermissionError:
    pass
else:
    sys.exit(1)
Path("answer").write_text(json.dumps({"files": {"demo.txt": "blue\\n"}, "evidence": []}))
"""


def _worker(root):
    work = root / "work"
    work.mkdir()
    marker = root / "outside"
    marker.write_text("synthetic")
    result = isolation.run(work, ["/usr/bin/python3", "-I", "-S", "-c", WORKER, str(marker)])
    if result["status"] != "passed":
        raise RuntimeError("Isolation check failed")
    usage = dict(input_tokens=8, output_tokens=2, total_tokens=10)
    event = dict(status="SUCCESS", num_turns=1, usage=usage, response=(work / "answer").read_text())
    return '{"event":"init"}\n' + json.dumps(dict(event="result", result=event))


class _Fixture(StreamRequestHandler):
    """One synthetic scope only. Never execute a supplied command or use a real profile."""

    def handle(self):
        grant = None
        while raw := self.rfile.readline(16384):
            request = json.loads(raw)
            scope, action = request["scope"], request["action"]
            server = self.server
            if scope != (server.base if action == "inspect" else server.job):
                return
            server.actions.append(action)
            reply = dict(digest=guard_backend.digest(raw.rstrip(b"\n")))
            if action == "inspect":
                reply.update(account="demo", auth="subscription", confirmed=True,
                             available=True, bounded=True, isolated=True)
            elif action == "permit":
                grant = secrets.token_hex(32)
                reply.update(allowed=True, ticket=grant, token_limit=scope["tokens"])
            elif action == "launch" and grant and request["ticket"] == grant and request["prompt"] == PROMPT:
                grant = None
                reply.update(complete=True, tokens=10, stream=_worker(server.root))
            else:
                return
            self.wfile.write(json.dumps(reply).encode() + b"\n")


@contextmanager
def fixture(root, handler=_Fixture):
    root = root.resolve()
    gateway = root / "gateway"
    gateway.mkdir(mode=0o700)
    profile = root / "empty"
    profile.mkdir(mode=0o700)
    backend = root / "guard"
    backend.write_bytes(Path(guard_backend.__file__).read_bytes())
    backend.chmod(0o500)
    guard = LocalGuard(backend, hashlib.sha256(backend.read_bytes()).hexdigest(), gateway_dir=gateway)
    binary = root / "worker"
    binary.write_text(WORKER)
    binary.chmod(0o500)
    target = Host(binary, guard_backend.digest(binary.read_bytes()), profile, "demo")
    request = Request("a"*64, "Demo", "agy", target, guard_backend.digest(PROMPT.encode()), 16, model=MODEL)
    lease = Lease(request, secrets.token_hex(16), "subscription", True, True, True, True, True)
    endpoint = gateway / "provider.sock"
    with UnixStreamServer(str(endpoint), handler) as server:
        endpoint.chmod(0o600)
        server.root = root
        server.job = _job(lease)
        server.base = {k: server.job[k] for k in guard_backend.BASE}
        server.actions = []
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield guard, lease, server
        finally:
            server.shutdown()
            thread.join()


def rehearse():
    with tempfile.TemporaryDirectory() as tmp, fixture(Path(tmp)) as (guard, lease, server):
        proof = guard.inspect("agy", lease.request.target, 16, MODEL)
        if not (proof.confirmed and proof.bounded and proof.isolated and guard.permit(lease)):
            raise RuntimeError("No fixture grant")
        stream = guard.launch(lease, PROMPT.encode(), 10, 8192)
        message, tokens = _response("agy", stream)
        candidate = proposal(message, tokens, {"demo.txt": "red\n"})
        if candidate["status"] != "review" or "-red\n+blue\n" not in candidate["patch"]:
            raise RuntimeError("Invalid fixture proposal")
        duplicate = guard._call("permit", _job(lease))
        if duplicate.get("allowed") is not False or duplicate.get("reason") != "duplicate_reservation":
            raise RuntimeError("Missing duplicate reservation denial")
        if server.actions.count("launch") != 1:
            raise RuntimeError("Unexpected worker count")
        return dict(mode="offline", state="passed", ready=False, launches=1,
                    replay_rejected=True, filesystem_denied=True, network_denied=True,
                    fixture_tokens=tokens, patch=candidate["patch"])


def main(argv):
    parser = argparse.ArgumentParser(prog="agentc guard")
    parser.add_argument("action", choices=["rehearse"])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = rehearse()
    except (OSError, RuntimeError, ValueError, LookupError, TypeError):
        result = dict(mode="offline", state="blocked", ready=False)
    passed = result["state"] == "passed"
    if args.json:
        print(json.dumps(result))
    elif passed:
        print("نجحت تجربة العزل ومنع تكرار التنفيذ محلياً. لم تُستخدم اشتراكات.")
        print(result["patch"])
    else:
        print("تعذرت تجربة الحارس المحلي.")
    return 0 if passed else 1
