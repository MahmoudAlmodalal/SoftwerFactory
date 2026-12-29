#!/usr/bin/python3 -I
"""Standalone Linux guard. The private gateway owns the metered host sandbox."""

import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import sqlite3
import stat
import struct
import sys
import time
from contextlib import closing


BASE = {"host", "account", "binary", "sha256", "profile", "tokens", "argv"}
JOB = {"id", "task", "revision", "attempt", "prompt_sha256"}
LIMIT = 8 << 20


def require(condition):
    if not condition:
        raise PermissionError("Guard denied")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def private(path, kind):
    info = path.lstat()
    require(path == path.resolve(strict=True) and kind(info.st_mode)
            and info.st_uid == os.geteuid() and not info.st_mode & 0o077)


def validate(request):
    action, scope = request["action"], request["scope"]
    require(request["protocol"] == "agentc.guard.v1"
            and re.fullmatch("[0-9a-f]{32}", request["nonce"])
            and action in ("inspect", "permit", "launch"))
    extra = {"ticket", "prompt", "timeout_seconds", "output_limit"} if action == "launch" else set()
    require(set(request) == {"protocol", "action", "nonce", "scope"} | extra)
    require(set(scope) == (BASE if action == "inspect" else BASE | JOB))
    require(scope["host"] in ("codex", "claude", "agy", "opencode")
            and isinstance(scope["account"], str) and scope["account"].strip()
            and type(scope["tokens"]) is int and scope["tokens"] > 0
            and isinstance(scope["argv"], list) and scope["argv"][0] == scope["host"]
            and all(isinstance(arg, str) for arg in scope["argv"]))
    if action != "inspect":
        require(re.fullmatch("[0-9a-f]{32}", scope["id"])
                and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,63}", scope["task"])
                and re.fullmatch("[0-9a-f]{64}", scope["revision"])
                and re.fullmatch("[0-9a-f]{64}", scope["prompt_sha256"])
                and type(scope["attempt"]) is int and 1 <= scope["attempt"] <= 3)
    if action == "launch":
        require(type(request["timeout_seconds"]) is int and 1 <= request["timeout_seconds"] <= 300
                and type(request["output_limit"]) is int and 1 <= request["output_limit"] <= LIMIT
                and digest(request["prompt"].encode()) == scope["prompt_sha256"]
                and re.fullmatch("[0-9a-f]{64}", request["ticket"]))
    private(Path(scope["profile"]), stat.S_ISDIR)
    binary = Path(scope["binary"])
    require(binary == binary.resolve(strict=True) and binary.is_file() and os.access(binary, os.X_OK))
    pin = hashlib.sha256()
    with binary.open("rb") as src:
        for block in iter(lambda: src.read(1 << 20), b""):
            pin.update(block)
    require(pin.hexdigest() == scope["sha256"])


def now():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def ticket(root, scope, supplied=None):
    """Commit redemption before I/O. Retain spent IDs to prevent reissuing a lease."""
    path = root / "tickets.db"
    try:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        pass
    private(path, stat.S_ISREG)
    require(path.stat().st_nlink == 1)
    pin = digest(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode())
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    with closing(sqlite3.connect(path, timeout=0.4)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS tickets(
            id TEXT PRIMARY KEY, scope TEXT, token TEXT, boot TEXT, expires INTEGER)""")
        if supplied is None:
            value = secrets.token_hex(32)
            inserted = db.execute("INSERT INTO tickets VALUES (?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                                  (scope["id"], pin, digest(value.encode()), boot, now() + 30_000_000_000))
            if not inserted.rowcount:
                return None
            return value
        key = (scope["id"], pin, digest(supplied.encode()), boot, now())
        row = db.execute("""SELECT expires FROM tickets
            WHERE id=? AND scope=? AND token=? AND boot=? AND expires>?""", key).fetchone()
        require(row)
        db.execute("UPDATE tickets SET token=NULL WHERE id=?", (scope["id"],))
        return row[0]


def exchange(peer, reader, action, scope, limit=16384, **fields):
    payload = json.dumps(dict(protocol="agentc.guard.v1", action=action, scope=scope,
                              nonce=secrets.token_hex(16), **fields), allow_nan=False).encode()
    peer.sendall(payload + b"\n")
    line = reader.readline(limit + 1)
    require(len(line) <= limit and line.endswith(b"\n"))
    reply = json.loads(line)
    require(reply["digest"] == digest(payload))
    return reply


def handle(request, root):
    private(root, stat.S_ISDIR)
    validate(request)
    action, scope = request["action"], request["scope"]
    expires = ticket(root, scope, request["ticket"]) if action == "launch" else None
    address = root / "provider.sock"
    private(address, stat.S_ISSOCK)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(1.5)
        peer.connect(str(address))
        _, uid, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        require(uid == os.geteuid())
        with peer.makefile("rb") as reader:
            base = {k: scope[k] for k in BASE}
            proof = exchange(peer, reader, "inspect", base)
            require(proof["account"] == scope["account"]
                    and proof["auth"] == ("free" if scope["host"] == "opencode" else "subscription")
                    and all(type(proof[k]) is bool for k in ("confirmed", "available", "isolated", "bounded")))
            if action == "inspect":
                return {k: proof[k] for k in ("account", "auth", "confirmed", "available", "isolated", "bounded")}
            require(all(proof[k] for k in ("confirmed", "available", "isolated", "bounded")))
            if action == "permit":
                value = ticket(root, scope)
                if value is None:
                    return dict(allowed=False, reason="duplicate_reservation")
                return dict(allowed=True, ticket=value)
            # Ask for a provider reservation only after the broker has committed.
            # Never forward a prompt before fresh approval on this same connection.
            grant = exchange(peer, reader, "permit", scope)
            require(grant["allowed"] is True and type(grant["token_limit"]) is int
                    and grant["token_limit"] == scope["tokens"]
                    and re.fullmatch("[A-Za-z0-9_-]{32,256}", grant["ticket"])
                    and now() < expires)
            timeout, limit = request["timeout_seconds"], request["output_limit"]
            peer.settimeout(timeout)
            reply = exchange(peer, reader, "launch", scope, limit=limit * 6 + 16384,
                             ticket=grant["ticket"], prompt=request["prompt"],
                             timeout_seconds=timeout, output_limit=limit)
            require(reply["complete"] is True and type(reply["tokens"]) is int
                    and 0 < reply["tokens"] <= scope["tokens"] and len(reply["stream"].encode()) <= limit)
            return dict(complete=True, stream=reply["stream"], tokens=reply["tokens"])


if __name__ == "__main__":
    try:
        # If the coordinator disappears, close the provider connection even mid-permit.
        require(ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) == 0)
        require(os.getppid() == int(os.environ["AGENTC_COORDINATOR_PID"]))
        raw = sys.stdin.buffer.read(64 * 1024 * 1024 + 1)
        require(len(raw) <= 64 * 1024 * 1024)
        result = handle(json.loads(raw), Path(os.environ["AGENTC_GATEWAY_DIR"]))
        print(json.dumps(dict(result, digest=digest(raw))))
    except (OSError, ValueError, TypeError, LookupError, AttributeError, RecursionError, sqlite3.Error):
        sys.exit(1)
