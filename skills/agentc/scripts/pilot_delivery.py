"""Loopback deployment of the two bundled Python examples. No project commands."""
import argparse
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing


ROOT = Path(__file__).resolve().parents[3]
APPS = {
    "clinic": ("clinic-pilot", ("server.py", "index.html"), 8765),
    "exam": ("pilots", ("exam.py", "exam.html", "sw.js"), 8766),
}


def bundle(app):
    folder, names, *_ = APPS[app]
    files = {}
    for name in names:
        path = ROOT / "examples" / folder / name
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("Unexpected source path")
        files[name] = path.read_bytes()
    pins = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest(), files


def private(root):
    root = root.absolute()
    if root.resolve() != root or root.is_relative_to(ROOT):
        raise ValueError("Use a private directory outside the project")
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    if root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise ValueError("Expected a private directory")
    return root


def backup(source, target):
    if source.is_symlink() or not source.is_file() or target.is_symlink() or target.exists():
        raise ValueError("Unsafe snapshot path")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as old, \
            closing(sqlite3.connect(target)) as new:
        old.backup(new)
        if new.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Snapshot failed integrity check")
    return hashlib.sha256(target.read_bytes()).hexdigest()


def health(app, port, pid, pin):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        client.request("GET", "/health")
        response = client.getresponse()
        row = json.loads(response.read(65536))
        return response.status == 200 and row == dict(app=app, pid=pid, digest=pin)
    finally:
        client.close()


def observe(base, app, port, policy, actor, event_id):
    """Take a single approved availability sample. Export remains separately authorized."""
    from monitoring import Monitor

    receipt = json.loads((base / "deployment.json").read_text())
    if receipt["app"] != app or receipt["url"] != f"http://127.0.0.1:{port}":
        raise ValueError("Review the current deployment")

    def live():
        current = json.loads((base / "deployment.json").read_text())
        return current["digest"] if current == receipt else None

    def measure(pin):
        try:
            return health(app, port, receipt["pid"], pin)
        except (OSError, ValueError, http.client.HTTPException):
            return False

    monitor = Monitor(policy, actor, live, ["availability"], 3600)
    incident = monitor.probe("availability", measure, event_id=event_id)
    return dict(app=app, digest=receipt["digest"], incident=incident)


def serve(app, base, pin, port, minutes=60):
    expected, files = bundle(app)
    if pin != expected:
        raise ValueError("Review the changed package")
    entry = APPS[app][1][0]
    with (base / "deployment.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        release = base / pin
        if not release.exists():
            with tempfile.TemporaryDirectory(dir=base) as tmp:
                stage = Path(tmp) / "release"
                stage.mkdir()
                for name, data in files.items():
                    (stage / name).write_bytes(data)
                stage.rename(release)
        if (release.is_symlink() or set(p.name for p in release.iterdir()) != set(files)
                or any((release / k).is_symlink() or (release / k).read_bytes() != v for k, v in files.items())):
            raise ValueError("Installed package changed")
        db = base / "data.sqlite3"
        if db.is_symlink():
            raise ValueError("Unexpected database link")
        if db.exists():
            backup(db, base / f"before-{time.time_ns()}.sqlite3")
        args = [sys.executable, "-I", "-B", "-S", str(release / entry), "--db", str(db),
                "--port", str(port)]
        if app == "exam":
            args.extend(["--minutes", str(minutes)])
        with subprocess.Popen(args, cwd=release, env={"LANG": "C.UTF-8", "AGENTC_DEMO_DIGEST": pin}, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                              pass_fds=(lock.fileno(),)) as child:
            previous = signal.signal(signal.SIGTERM, lambda *_: child.terminate())
            try:
                url = child.stdout.readline().strip().rstrip("/")
                if url != f"http://127.0.0.1:{port}" or not health(app, port, child.pid, pin):
                    raise RuntimeError("Startup health check failed")
                receipt = dict(app=app, url=url, digest=pin, state="healthy", pid=child.pid)
                temp = base / "deployment.tmp"
                temp.write_text(json.dumps(receipt))
                temp.replace(base / "deployment.json")
                print(json.dumps(receipt), flush=True)
                return child.wait()
            finally:
                signal.signal(signal.SIGTERM, previous)
                if child.poll() is None:
                    child.terminate()


def main(argv):
    parser = argparse.ArgumentParser(prog="agentc demo")
    parser.add_argument("action", choices=["plan", "serve", "health", "monitor", "snapshot", "restore"])
    parser.add_argument("app", choices=APPS)
    parser.add_argument("--root", type=Path, default=Path.home()/".local/state/agentc-demos")
    parser.add_argument("--port", type=int)
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("--digest")
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--actor")
    parser.add_argument("--event")
    args = parser.parse_args(argv)
    port = args.port if args.port is not None else APPS[args.app][2]
    if not 1024 <= port <= 65535 or args.minutes < 1:
        parser.error("Invalid port or duration")
    if args.action == "plan":
        pin, files = bundle(args.app)
        print(json.dumps(dict(app=args.app, digest=pin, files=list(files), port=port)))
        return 0
    base = private(private(args.root) / args.app)
    if args.action == "serve":
        return serve(args.app, base, args.digest, port, args.minutes)
    if args.action == "monitor":
        from policy import Policy
        if not args.store or not args.actor or not args.event:
            parser.error("Specify coordinator store, actor and event")
        print(json.dumps(observe(base, args.app, port, Policy(args.store, base), args.actor, args.event)))
        return 0
    if args.action == "health":
        receipt = json.loads((base / "deployment.json").read_text())
        if (receipt["digest"] != bundle(args.app)[0] or receipt["url"] != f"http://127.0.0.1:{port}"
                or not health(args.app, port, receipt["pid"], receipt["digest"])):
            raise ValueError("Unhealthy deployment")
        print(json.dumps(receipt))
        return 0
    db = base / "data.sqlite3"
    if args.action == "snapshot":
        target = base / f"backup-{time.time_ns()}.sqlite3"
        print(json.dumps(dict(digest=backup(db, target), snapshot=str(target))))
        return 0
    source = args.snapshot
    if (not source or source.parent != base or source.is_symlink() or source == db
            or source.suffix != ".sqlite3" or hashlib.sha256(source.read_bytes()).hexdigest() != args.digest):
        raise ValueError("Expected a matching snapshot in the selected app directory")
    with (base / "deployment.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            restored = Path(tmp) / "restored.db"
            backup(source, restored)
            with closing(sqlite3.connect(restored)) as check:
                check.execute("SELECT * FROM " + ("bookings" if args.app == "clinic" else "exam") + " LIMIT 0")
            if db.exists():
                backup(db, base / f"rollback-{time.time_ns()}.sqlite3")
            if any(Path(str(db)+suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
                raise ValueError("Reconcile database journals first")
            restored.replace(db)
    print(json.dumps(dict(app=args.app, state="restored", digest=args.digest)))
    return 0
