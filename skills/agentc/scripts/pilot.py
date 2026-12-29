"""Supervised synthetic proposals. Never accepts a project, arbitrary prompt or executable."""
import argparse
import fcntl
import hashlib
import json
import os
import pwd
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import benchmark
import planning
from host_cli import agent_choice
from pilot_delivery import private
from subscription import _response, command, proposal, wire_prompt
from subscription_runner import _invoke


AGY = ("agy", "gemini-4-neon-low")
ARMS = ("baseline", "agentc", "without_skill", "with_skill")
CASES = {
    "clinic": ("reschedule.py",
               "Implement reschedule(db,owner,booking_id,slot,slots) for SQLite bookings"
               "(id,owner,slot UNIQUE,reminded). Inside an existing immediate transaction, "
               "return HTTP integer 400 for invalid slot or ID, 403 for non-owner, 409 for "
               "occupied slot and 200 for success. Keep the old slot on conflict, reset reminded "
               "only when the slot changes. No commit. Use Python standard library."),
    "exam": ("submission.py",
             "Implement submit(db,answer,now,deadline) in Python using SQLite submission"
             "(attempt INTEGER PRIMARY KEY,answer,outcome). Single synthetic attempt 1. "
             "Use server time, return accepted before deadline and late-review otherwise, "
             "return original outcome on identical retry, reject conflicting answers with ValueError."),
}
SKILL = "Check path boundaries, preserve existing interfaces, and reason about a negative example before returning code."
LIMIT = 120
DEFAULT_TARGET = 50_000


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def tasks():
    return list(CASES) + [f"{arm}/{case}" for arm in ARMS for case in benchmark.CASES]


def exercise(name):
    if name in CASES:
        path, goal = CASES[name]
        return goal, {path: None}
    arm, case = name.split("/")
    goal = benchmark.CASES[case][1]
    path = "skills/agentc/scripts/" + ("agentc.py" if case in ("menu", "routing") else "adopt.py")
    text = None
    if path.endswith("/agentc.py"):
        text = subprocess.check_output(
            ["/usr/bin/git", "--no-replace-objects", "show", benchmark.START + ":" + path],
            cwd=benchmark.ROOT, text=True, timeout=10, env={"PATH": "/usr/bin:/bin"} )
    return goal, {path: text}


def prompt(name, attempt):
    goal, context = exercise(name)
    instruction = ("Synthetic exercise only. Do not use tools or open files. "
                   "Return only JSON with files (exact context path to complete new text) "
                   "and evidence (list of strings). No markdown.")
    body = dict(context=context, attempt=attempt, instruction=instruction)
    if name.startswith("baseline/"):
        body["objective"] = goal
    else:
        feature = dict(id=name.split("/")[-1], title=goal, acceptance=goal, allowed_paths=list(context))
        work = planning.schedule(dict(name="synthetic", constraints=instruction, features=[feature]))
        body["task"] = work["tasks"][1]
        if name.startswith("with_skill/"):
            body["skills"] = {"review-boundaries": SKILL}
    return json.dumps(body, sort_keys=True), context


def host_info(agent):
    name, model = agent
    if name not in ("agy", "opencode", "codex"):
        raise ValueError("Unsupported supervised agent")
    command(name, model)
    program = shutil.which(name)
    if not program or not Path(program).is_absolute():
        raise ValueError("Host unavailable")
    path = Path(program).resolve(strict=True)
    with path.open("rb") as stream:
        pin = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1048576), b""):
            pin.update(chunk)
    return dict(host=name, model=model, binary=str(path), sha256=pin.hexdigest())


def batch(history, names, agent, target):
    if not 1 <= len(names) <= (5 if history else 1) or len(names) != len(set(names)):
        raise ValueError("Approve one first run, then up to five distinct tasks")
    if any(row["state"] in ("running", "unknown") for row in history):
        raise ValueError("Reconcile the last run before dispatch")
    if any(name not in tasks() for name in names) or not 1 <= target <= 10_000_000:
        raise ValueError("Invalid exercise or target")
    info = host_info(agent)
    previous = [row for row in history if "/" in row["task"]]
    if any("/" in name for name in names):
        if agent != AGY or any(name in CASES for name in names):
            raise ValueError("Use a separate frozen Antigravity comparison batch")
        if len({name.split("/")[0] for name in names}) != 1:
            raise ValueError("Use one comparison arm per batch")
        arm = names[0].split("/")[0]
        if any(ARMS.index(row["task"].split("/")[0]) > ARMS.index(arm) for row in previous):
            raise ValueError("Comparison arm already frozen")
        latest = {row["task"]: row for row in previous}
        done = {key for key, row in latest.items() if row["state"] == "accepted"
                or (row["attempt"] == 3 and row["state"] in ("repair", "blocked", "reconciled"))}
        if any(f"{prior}/{case}" not in done for prior in ARMS[:ARMS.index(arm)] for case in benchmark.CASES):
            raise ValueError("Finish each arm in order")
        if any(row["agent"] != info or row["target"] != target or row["suite"] != suite() for row in previous):
            raise ValueError("Frozen comparison controls changed")
    jobs = []
    for name in names:
        prior = [r for r in history if r["task"] == name]
        if len(prior) >= 3 or (prior and prior[-1]["state"] in ("review", "accepted")):
            raise ValueError("Review pending or attempt limit reached")
        number = len(prior) + 1
        text, _ = prompt(name, number)
        jobs.append(dict(task=name, attempt=number, prompt_sha256=fingerprint(text)))
    plan = dict(mode="supervised", agent=info, jobs=jobs, target=target, hard_cap=False,
                timeout=LIMIT, suite=suite(), previous_tokens=sum(row["tokens"] or 0 for row in history),
                ledger=fingerprint(history))
    return dict(plan, approval=fingerprint(plan))


def suite():
    return fingerprint([benchmark.START, benchmark.SUITE, SKILL, LIMIT,
                        hashlib.sha256(Path(planning.__file__).read_bytes()).hexdigest(),
                        hashlib.sha256(Path(__file__).read_bytes()).hexdigest()])


def invoke(info, text):
    deadline = time.monotonic() + LIMIT
    host, model = info["host"], info["model"]
    if host_info((host, model)) != info:
        raise PermissionError("Changed host")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(PATH="/usr/bin:/bin", HOME=tmp, TMPDIR=tmp, LANG="C.UTF-8")
        if host == "opencode":
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps(dict(permission="deny", autoupdate=False, share="disabled"))
        elif host == "agy":
            env["HOME"] = str(Path.home())
        else:
            env["CODEX_HOME"] = str(Path.home()/".codex")
            # npm installs Codex as a Node launcher, with node next to its entry point.
            env["PATH"] = str(Path(shutil.which("codex")).parent) + ":/usr/bin:/bin"
            login = _invoke([info["binary"], "login", "status"], tmp, env, b"",
                            min(deadline, time.monotonic()+10), 16384, status=True)
            if login.strip() != "Logged in using ChatGPT":
                raise PermissionError("ChatGPT sign-in required")
        data = wire_prompt(host, text).encode()
        raw = _invoke([info["binary"], *command(host, model)[1:]], tmp, env, data,
                      deadline, 1048576)
        return _response(host, raw)


def save(root, history):
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
        json.dump(history, stream, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    Path(stream.name).replace(root/"history.json")
    fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def review_keys():
    path = Path(pwd.getpwuid(os.geteuid()).pw_dir) / ".agentc-qualification" / "keys.json"
    for item in (path.parent, path):
        if (item.resolve(strict=True) != item or item.stat().st_uid != os.geteuid()
                or item.stat().st_mode & 0o077):
            raise PermissionError("Private review keys required")
    if not path.is_file() or path.stat().st_nlink != 1:
        raise PermissionError("Expected a regular keyring")
    return json.loads(path.read_text())["reviewer"]


def check_receipt(path, row, verdict, measurement):
    """The independent evaluator signs the exact attempt and its final outcome."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:
        raise ValueError("Install cryptography for receipt verification") from exc
    envelope = json.loads(path.read_bytes())
    reviewer = envelope["reviewer"]
    if not isinstance(reviewer, str) or reviewer == row["agent"]["host"]:
        raise ValueError("Independent reviewer required")
    expected = dict(schema="agentc.pilot.v1", reviewer=reviewer, task=row["task"],
                    approval=row["approval"], attempt=row["attempt"], suite=row["suite"],
                    patch=row.get("patch"), verdict=verdict, measurement=measurement)
    payload = json.dumps(expected, sort_keys=True, separators=(",", ":")).encode()
    if envelope["result"] != expected:
        raise ValueError("Stale or mismatched review")
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(review_keys()[reviewer]))
        key.verify(bytes.fromhex(envelope["signature"]), payload)
    except InvalidSignature as exc:
        raise ValueError("Invalid signature") from exc
    return hashlib.sha256(payload).hexdigest()


def run(root, history, plan):
    for job in plan["jobs"]:
        text, context = prompt(job["task"], job["attempt"])
        if fingerprint(text) != job["prompt_sha256"]:
            raise ValueError("Changed exercise")
        row = dict(job, state="running", tokens=None, seconds=None, cost_cents=None,
                   agent=plan["agent"], approval=plan["approval"], suite=plan["suite"],
                   target=plan["target"], started=int(time.time()))
        history.append(row)
        save(root, history)
        start = time.monotonic()
        try:
            message, used = invoke(plan["agent"], text)
            row["tokens"] = used
            result = proposal(message, used, context)
            row["state"] = result["status"]
            if row["state"] == "review":
                data = result["patch"].encode()
                pin = hashlib.sha256(data).hexdigest()
                path = root / (pin + ".patch")
                if not path.exists():
                    with path.open("xb") as out:
                        out.write(data)
                if path.is_symlink() or path.read_bytes() != data:
                    raise ValueError("Changed proposal")
                row["patch"] = pin
        except (ValueError, OSError, LookupError, TypeError, RecursionError, subprocess.SubprocessError):
            row["state"] = "unknown"
        row["seconds"] = round(time.monotonic()-start, 3)
        row["over_target"] = row["tokens"] is not None and row["tokens"] > plan["target"]
        save(root, history)
        if row["state"] != "review" or row["over_target"]:
            break


def report(history):
    trials = [row for row in history if "/" in row["task"]]
    totals = {}
    for arm in ARMS:
        rows = [row for row in trials if row["task"].startswith(arm + "/")]
        totals[arm] = dict(attempts=len(rows), tokens=sum(row["tokens"] or 0 for row in rows),
                           seconds=round(sum(row["seconds"] or 0 for row in rows), 3),
                           accepted=sum(row["state"] == "accepted" for row in rows),
                           first_pass=sum(row["state"] == "accepted" and row["attempt"] == 1 for row in rows),
                           repairs=sum(row["attempt"] > 1 for row in rows),
                           failures=sum(row["state"] in ("blocked", "repair") for row in rows),
                           human_seconds=sum(row.get("human_seconds", 0) for row in rows))
    return dict(mode="supervised", strict_eligible=False, records=history,
                tokens=sum(row["tokens"] or 0 for row in history),
                unknown_usage=sum(row["tokens"] is None for row in history),
                comparison=dict(expected=20, arms=totals, submitted=len({r["task"] for r in trials}),
                                decision="UNRESOLVED", cost_cents=None))


def main(argv):
    parser = argparse.ArgumentParser(prog="agentc pilot")
    parser.add_argument("action", choices=("plan", "run", "resume", "report", "review", "reconcile"))
    parser.add_argument("--task", action="append", choices=tasks())
    parser.add_argument("--agent", type=agent_choice, default=AGY)
    parser.add_argument("--target", type=int, default=DEFAULT_TARGET)
    parser.add_argument("--approve")
    parser.add_argument("--store", type=Path, default=Path.home()/".local/state/agentc-supervised")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--tokens", type=int)
    parser.add_argument("--human-seconds", type=int)
    parser.add_argument("--verdict", choices=("accepted", "repair"))
    args = parser.parse_args(argv)
    root = private(args.store)
    with (root/"pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = root / "history.json"
        history = json.loads(path.read_text()) if path.exists() else []
        if args.action in ("run", "resume", "plan"):
            plan = batch(history, args.task or ["clinic"], args.agent, args.target)
            plan["approval"] = fingerprint([str(root), plan["approval"]])
            if args.action == "plan":
                print(json.dumps(plan, ensure_ascii=False, indent=2))
                return 0
            if args.approve != plan["approval"] or bool(history) != (args.action == "resume"):
                parser.error("Use the exact plan approval and resume only after the first run")
            run(root, history, plan)
        elif args.action in ("review", "reconcile"):
            if not args.receipt or not args.receipt.is_file() or not args.receipt.stat().st_size:
                parser.error("Independent receipt required")
            if not args.task or len(args.task) != 1:
                parser.error("Choose one exercise")
            row = next((r for r in reversed(history) if r["task"] == args.task[0]), None)
            if not row or args.approve != row["approval"]:
                parser.error("Missing original run approval")
            reviewing = args.action == "review"
            pin = check_receipt(args.receipt, row, args.verdict if reviewing else "reconciled",
                                args.human_seconds if reviewing else args.tokens)
            if any(pin == r.get("receipt") for r in history):
                parser.error("Repeated receipt")
            if args.action == "review":
                if (row["state"] != "review" or not args.verdict
                        or args.human_seconds is None or args.human_seconds < 0):
                    parser.error("Expected pending review, human time and verdict")
                if hashlib.sha256((root/(row["patch"]+".patch")).read_bytes()).hexdigest() != row["patch"]:
                    parser.error("Stale proposal")
                row.update(state=args.verdict, receipt=pin, human_seconds=args.human_seconds)
            else:
                if row["state"] not in ("unknown", "running") or args.tokens is None or args.tokens < 0:
                    parser.error("Expected unknown execution with measured tokens")
                row.update(state="reconciled", receipt=pin, tokens=args.tokens)
            save(root, history)
        print(json.dumps(report(history), ensure_ascii=False, indent=2))
        return int(args.action in ("run", "resume") and
                   (history[-1]["state"] != "review" or history[-1]["over_target"]))
