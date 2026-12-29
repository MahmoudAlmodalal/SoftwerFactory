"""Linux CLI transport for an operator's isolated, quota-enforced subscriptions."""

import copy
import hashlib
import json
import os
import re
import selectors
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from subscription import COMMANDS, billing, command


@dataclass(frozen=True)
class Host:
    binary: Path
    sha256: str
    profile: Path
    account: str


@dataclass(frozen=True)
class Request:
    revision: str
    task: str
    host: str
    target: Host
    prompt_sha256: str
    tokens: int
    attempt: int = 1
    model: str | None = None


@dataclass(frozen=True)
class Lease:
    request: Request
    identifier: str
    auth: str
    approved: bool
    confirmed: bool
    available: bool
    bounded: bool
    isolated: bool


def _verify(target):
    if (not isinstance(target, Host) or not isinstance(target.account, str)
            or not target.account.strip() or not target.profile.is_dir()
            or target.profile.resolve() != target.profile
            or target.profile.stat().st_mode & 0o077
            or not target.binary.is_file() or target.binary.resolve() != target.binary
            or not os.access(target.binary, os.X_OK)):
        raise PermissionError("Expected a private profile and a pinned executable")
    digest = hashlib.sha256()
    with target.binary.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != target.sha256:
        raise PermissionError("Host binary changed")


def _invoke(argv, cwd, env, data, deadline, limit, *, status=False, capture_failure=False):
    """Drain while writing, including stderr, without unbounded communicate buffers."""
    output = bytearray()
    with selectors.DefaultSelector() as poll, subprocess.Popen(
        argv, cwd=cwd, env=env, start_new_session=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as child:
        try:
            poll.register(child.stdout, selectors.EVENT_READ)
            poll.register(child.stderr, selectors.EVENT_READ)
            pending = memoryview(data)
            if pending:
                poll.register(child.stdin, selectors.EVENT_WRITE)
            else:
                child.stdin.close()
            while poll.get_map():
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("Host deadline exceeded")
                for key, _ in poll.select(left):
                    if key.fileobj is child.stdin:
                        pending = pending[os.write(key.fd, pending[:4096]):]
                        if not pending:
                            poll.unregister(child.stdin)
                            child.stdin.close()
                        continue
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        poll.unregister(key.fileobj)
                        continue
                    limit -= len(chunk)
                    if limit < 0:
                        raise ValueError("Host output limit exceeded")
                    if status or key.fileobj is child.stdout:
                        output.extend(chunk)
            if child.wait(timeout=max(0, deadline - time.monotonic())):
                if capture_failure:
                    raise subprocess.CalledProcessError(child.returncode, argv[0], output=bytes(output))
                raise OSError("Host failed")
        finally:
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    return output.decode("utf-8")


def _check_login(request, cwd, env, deadline):
    binary = request.target.binary
    if request.host == "codex":
        raw = _invoke([binary, "login", "status"], cwd, env, b"", deadline,
                      16384, status=True)
        if raw.strip() == "Logged in using ChatGPT":
            return
    else:
        raw = _invoke([binary, "auth", "status", "--json"], cwd, env, b"",
                      deadline, 16384, status=True)
        info = json.loads(raw)
        if (isinstance(info, dict) and info.get("loggedIn") is True
                and info.get("authMethod") == "claude.ai"
                and info.get("subscriptionType") in ("pro", "max", "team", "enterprise")
                and info.get("apiProvider") == "firstParty"):
            return
    raise PermissionError("Subscription login not verified")


class SubscriptionRunner:
    """Share across threads. reserve and run must run in the same worker thread.

    The trusted broker must enforce isolation and a hard cap outside the CLI.
    consume must atomically revalidate identity, approval and remaining quota,
    then redeem the exact lease once, including across coordinator restarts.
    """

    def __init__(self, revision, hosts, broker, *, timeout=120, output_limit=1048576):
        if (not re.fullmatch(r"[0-9a-f]{64}", revision)
                or type(timeout) is not int or not 1 <= timeout <= 300
                or type(output_limit) is not int or not 1 <= output_limit <= 8388608):
            raise ValueError("Invalid revision or process limits")
        self.revision = revision
        self._hosts = dict(hosts)
        self._broker = broker
        self._guard = getattr(broker, "guard", None)
        self._guarded_launch = getattr(self._guard, "launch", None)
        if getattr(self._guard, "binding", None) is not None and not callable(self._guarded_launch):
            raise PermissionError("A pinned guard must control the launch")
        self._timeout = timeout
        self._limit = output_limit
        self._local = threading.local()
        self._attempt = 1

    @property
    def broker(self):
        return self._broker

    def for_attempt(self, number, timeout=None):
        worker = copy.copy(self)
        if timeout is not None:
            if type(timeout) is not int or not 1 <= timeout <= 300:
                raise ValueError("Invalid attempt timeout")
            worker._timeout = min(timeout, self._timeout)
        worker._attempt = number
        worker._local = threading.local()
        return worker

    def finish(self, report):
        """Settle only after parsing usage, including denied proposals."""
        key = getattr(self._local, "pending", None)
        self._local.pending = None
        if key is not None and hasattr(self._broker, "settle"):
            if not self._broker.settle(key, report["status"], report["tokens"]):
                if self._broker.release(key):
                    report = {"status": "blocked", "tokens": 0}
                else:
                    report = {"status": "unknown", "tokens": report["tokens"]}
            report["reservation"] = key
        return report

    def reserve(self, host, prompt, tokens):
        self._local.lease = None
        if (host not in COMMANDS or host not in self._hosts
                or type(tokens) is not int or tokens <= 0):
            raise PermissionError("Unsupported subscription request")
        target = self._hosts[host]
        if host in ("agy", "opencode") and not self._guarded_launch:
            raise PermissionError("This host requires an enforcing guard")
        _verify(target)
        contract = json.loads(prompt)
        if host == "agy":
            contract = json.loads(contract["message"]["content"])
        model = contract["task"].get("model")
        command(host, model)
        task = contract["task"]["id"]
        if (not isinstance(task, str) or not task.strip()
                or type(contract["tokens"]) is not int or contract["tokens"] != tokens):
            raise PermissionError("Inconsistent task or cap")
        request = Request(self.revision, task, host, target,
                          hashlib.sha256(prompt.encode()).hexdigest(), tokens, self._attempt, model)
        lease = self._broker.reserve(request)
        flags = ("approved", "confirmed", "available", "bounded")
        if (not isinstance(lease, Lease) or lease.request != request
                or not isinstance(lease.identifier, str) or not lease.identifier.strip()
                or lease.auth != billing(host) or lease.isolated is not True
                or not all(getattr(lease, flag) is True for flag in flags)):
            raise PermissionError("Isolated subscription reservation denied")
        self._local.lease = lease
        self._local.pending = lease.identifier
        return dict(auth=lease.auth, **{flag: getattr(lease, flag) for flag in flags})

    def run(self, argv, prompt, tokens):
        lease = getattr(self._local, "lease", None)
        self._local.lease = None
        if lease is None:
            raise PermissionError("Missing or spent reservation")
        request = lease.request
        data = prompt.encode()
        if (argv != command(request.host, request.model) or type(tokens) is not int
                or tokens != request.tokens
                or hashlib.sha256(data).hexdigest() != request.prompt_sha256):
            raise PermissionError("Reservation does not match command")
        target = request.target
        _verify(target)
        if (self._guard is not getattr(self._broker, "guard", None)
                or self._broker.consume(lease) is not True):
            raise PermissionError("Subscription reservation no longer valid")
        if self._guarded_launch is not None:
            return self._guarded_launch(lease, data, self._timeout, self._limit)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            work = Path(tmp) / "work"
            home.mkdir(mode=0o700)
            work.mkdir(mode=0o700)
            env = {"HOME": str(home), "TMPDIR": tmp, "PATH": "/usr/bin:/bin",
                   "LANG": "C.UTF-8"}
            key = "CODEX_HOME" if request.host == "codex" else "CLAUDE_CONFIG_DIR"
            env[key] = str(target.profile)
            deadline = time.monotonic() + self._timeout
            _check_login(request, work, env, deadline)
            return _invoke([target.binary, *argv[1:]], work, env, data,
                           deadline, self._limit)
