"""Linux adapter for an operator-pinned, quota-enforcing subscription launcher."""

import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from broker import Proof
from subscription import COMMANDS, _response, command
from subscription_runner import _invoke


def _scope(host, target, tokens, model=None):
    if host not in COMMANDS or type(tokens) is not int or tokens < 1:
        raise PermissionError("Unsupported subscription scope")
    return dict(host=host, account=target.account, binary=str(target.binary),
                sha256=target.sha256, profile=str(target.profile), tokens=tokens,
                argv=list(command(host, model)))


def _job(lease):
    r = lease.request
    return dict(_scope(r.host, r.target, r.tokens, r.model), id=lease.identifier, task=r.task,
                revision=r.revision, attempt=r.attempt, prompt_sha256=r.prompt_sha256)


class LocalGuard:
    """Execute through an approved backend only. No direct CLI or API fallback.

    The pinned backend provides the actual host sandbox and hard quota. It must
    verify the profile, executable and subscription again inside that boundary.
    See docs/guard.md for the versioned protocol.
    """

    def __init__(self, executable, sha256, *, gateway_dir=None):
        path = Path(executable)
        if (path != path.resolve() or not re.fullmatch("[0-9a-f]{64}", sha256)):
            raise ValueError("Expected an absolute backend path and SHA-256 pin")
        self._path = path
        self._pin = sha256
        self._gateway_dir = None
        if gateway_dir is not None:
            directory = Path(gateway_dir)
            if directory != directory.resolve(strict=True) or not directory.is_dir():
                raise ValueError("Expected an absolute private gateway directory")
            self._gateway_dir = str(directory)
        self._pending = threading.local()

    @property
    def binding(self):
        pins = ["agentc.guard.v1", str(self._path), self._pin]
        if self._gateway_dir is not None:
            pins.append(self._gateway_dir)
        return hashlib.sha256(json.dumps(pins).encode()).hexdigest()

    def _call(self, action, scope, *, timeout=2, limit=16384, **params):
        deadline = time.monotonic() + timeout
        # Execute only bytes matching the pin. A path replacement during the
        # probe/permit/launch sequence cannot substitute a different program.
        if (self._path.resolve() != self._path or not self._path.is_file()
                or not os.access(self._path, os.X_OK)):
            raise PermissionError("Guard backend unavailable")
        payload = json.dumps(dict(protocol="agentc.guard.v1", action=action,
                                  nonce=secrets.token_hex(16), scope=scope, **params),
                             allow_nan=False).encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backend = root / "launcher"
            work = root / "work"
            work.mkdir(mode=0o700)
            digest = hashlib.sha256()
            with self._path.open("rb") as src, backend.open("xb") as dst:
                mode = os.fstat(src.fileno()).st_mode
                if not stat.S_ISREG(mode) or mode & 0o022:
                    raise PermissionError("Unsafe guard backend")
                for block in iter(lambda: src.read(1024 * 1024), b""):
                    digest.update(block)
                    dst.write(block)
            if digest.hexdigest() != self._pin or time.monotonic() >= deadline:
                raise PermissionError("Guard backend unavailable or changed")
            backend.chmod(0o500)
            env = dict(HOME=str(work), TMPDIR=str(work), LANG="C.UTF-8", PATH="/usr/bin:/bin")
            if self._gateway_dir is not None:
                env["AGENTC_GATEWAY_DIR"] = self._gateway_dir
                env["AGENTC_COORDINATOR_PID"] = str(os.getpid())
            try:
                raw = _invoke([backend], work, env, payload, deadline, limit)
                reply = json.loads(raw)
            except (ValueError, RecursionError, subprocess.SubprocessError) as exc:
                raise PermissionError("Invalid guard response") from exc
        if (not isinstance(reply, dict)
                or reply.get("digest") != hashlib.sha256(payload).hexdigest()):
            raise PermissionError("Guard response does not match request")
        return reply

    def inspect(self, host, target, tokens, model=None):
        reply = self._call("inspect", _scope(host, target, tokens, model))
        return Proof(*(reply.get(key) for key in (
            "account", "auth", "confirmed", "available", "bounded", "isolated"
        )))

    def permit(self, lease):
        # Authorize only. Do not launch work inside the broker transaction.
        self._pending.grant = None
        reply = self._call("permit", _job(lease))
        ticket = reply.get("ticket")
        if (reply.get("allowed") is not True or not isinstance(ticket, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", ticket)):
            return False
        self._pending.grant = lease, ticket, time.monotonic() + 30, self.binding
        return True

    def launch(self, lease, data, timeout, output_limit):
        grant = getattr(self._pending, "grant", None)
        self._pending.grant = None
        if (not grant or grant[0] != lease or grant[2] <= time.monotonic()
                or grant[3] != self.binding
                or lease.request.prompt_sha256 != hashlib.sha256(data).hexdigest()):
            raise PermissionError("Missing, spent or mismatched guard ticket")
        reply = self._call("launch", _job(lease), timeout=timeout,
                           limit=output_limit * 6 + 16384, ticket=grant[1],
                           timeout_seconds=timeout, output_limit=output_limit,
                           prompt=data.decode("utf-8"))
        stream = reply.get("stream")
        if (reply.get("complete") is not True or not isinstance(stream, str)
                or len(stream.encode()) > output_limit
                or type(reply.get("tokens")) is not int
                or not 0 < reply["tokens"] <= lease.request.tokens
                or _response(lease.request.host, stream)[1] != reply["tokens"]):
            raise ValueError("Unverified guard result")
        return stream
