"""Dispatch approved fixtures or subscription proposals in disposable worktrees."""

import argparse
import fcntl
import hashlib
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import isolation
import quality
import resolver
import subscription
from subscription_runner import SubscriptionRunner
from broker import LocalBroker
from policy import Policy
from design_gate import DecisionStore


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        env={
            "PATH": "/usr/bin:/bin",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_NO_REPLACE_OBJECTS": "1",
        },
        stderr=subprocess.DEVNULL,
        timeout=30,
    )


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value))
    pending.replace(path)


def positive(n):
    return type(n) is int and n > 0


def from_backlog(backlog, *, plan_id, budget, parallel, attempts, views=None):
    """Project the planning graph onto build jobs. Review gates stay external."""
    features = {f["id"]: f for f in backlog["features"]}
    tasks = []
    for row in backlog["tasks"]:
        if row["role"] != "Developer":
            continue
        if row.get("blockers") or not row.get("acceptance"):
            raise ValueError("Resolve planning blockers before dispatch")
        deps = features[row["feature"]]["depends"]
        choices = [a.copy() for a in attempts[row["id"]]]
        for attempt in choices:
            if row.get("model") and attempt["worker"] == row["tool"]:
                attempt.setdefault("model", row["model"])
        tasks.append(dict(
            row, scope=row["allowed_paths"], paths=row["allowed_paths"],
            views=row.get("views") or views, budget=row["token_ceiling"],
            depends=[dep + "-build" for dep in deps], attempts=choices,
        ))
    plan = dict(id=plan_id, tasks=tasks, budget=budget, parallel=parallel)
    validate(plan)
    return plan


def validate(plan):
    if (
        not positive(plan["budget"])
        or not positive(plan["parallel"])
        or plan["parallel"] > 32
    ):
        raise ValueError("Invalid limits")
    tasks = {t["id"]: t for t in plan["tasks"]}
    if not tasks or len(tasks) != len(plan["tasks"]):
        raise ValueError("Missing or repeated task")
    for key in [plan["id"], *tasks]:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", key):
            raise ValueError("Invalid identifier")
    modes = set()
    for t in tasks.values():
        for field in ("paths", "depends", "resources"):
            values = t.get(field, [])
            if not isinstance(values, list) or not all(
                isinstance(v, str) and v for v in values
            ):
                raise ValueError("Invalid task scope")
        if not t["paths"] or any(
            Path(p).is_absolute()
            or str(Path(p)) != p
            or p == "."
            or {".git", "..", ".agentc-data"} & set(Path(p).parts)
            for p in t["paths"]
        ):
            raise ValueError("Expected exact relative file paths")
        if not positive(t["budget"]) or not t["attempts"]:
            raise ValueError("Missing task limits")
        seen = set()
        for i, a in enumerate(t["attempts"]):
            if (
                not positive(a["cost"])
                or type(a.get("review_cost", 0)) is not int
                or a.get("review_cost", 0) < 0
                or not positive(a.get("timeout", 10))
                or a.get("timeout", 10) > 300
            ):
                raise ValueError("Invalid attempt limits")
            host = a["worker"]
            proposal = host in subscription.COMMANDS
            modes.add(proposal)
            if len(modes) > 1:
                raise ValueError("Do not combine fixture jobs and subscription proposals")
            code = a.get("code")
            if not isinstance(host, str) or not host.strip():
                raise ValueError("Expected worker")
            if proposal:
                subscription.command(host, a.get("model"))
                if code is not None or t["paths"] != t["allowed_paths"]:
                    raise ValueError("Subscription hosts only propose scoped diffs")
            elif not isinstance(code, str) or not code.strip():
                raise ValueError("Expected a fixture command")
            alternative = a.get("alternative", "")
            if not isinstance(alternative, str):
                raise ValueError("Expected a text alternative")
            approach = alternative.strip() if proposal else code
            if i and (not alternative.strip() or approach in seen):
                raise ValueError("Supply distinct approved alternatives")
            seen.add(approach)
    done = set()
    while len(done) < len(tasks):
        batch = {
            k for k, t in tasks.items() if set(t.get("depends", [])) <= done
        } - done
        if not batch:
            raise ValueError("Dependency cycle or unknown task")
        done.update(batch)
    return tasks


def ancestors(tasks, rows, key):
    """Topological application order, counting shared dependencies only once."""
    ordered = {}

    def collect(node):
        for dep in tasks[node].get("depends", []):
            if dep not in ordered:
                collect(dep)
                ordered[dep] = rows[dep]["history"][-1]

    collect(key)
    return list(ordered.values())


class ActiveSkills:
    """Operator-owned source of fresh, approved project skill instructions."""

    def __init__(self, plan, home):
        self.plan = plan
        self.home = Path(home)

    def read(self, project, task):
        pins = resolver.check_task(self.plan, project, self.home, task)
        result = {}
        for name, expected in pins.items():
            path = project / ".agents/skills" / name
            resolver.check_path(project, path)
            actual, files = resolver.snapshot(path)
            if actual != expected:
                raise PermissionError("Stale skill")
            result[name] = files["SKILL.md"].decode()
        return result


def propose(task, attempt, work, runner, active_skills, project):
    if runner is None:
        raise PermissionError("A trusted subscription runner is required")
    if task["skills"] and not isinstance(active_skills, ActiveSkills):
        raise PermissionError("Verified project skills required")
    instructions = active_skills.read(project, task) if task["skills"] else {}
    context = {}
    for path in task["paths"]:
        if not subscription.valid_path(path):
            raise PermissionError("Unsafe subscription path")
        source = work / path
        resolver.check_path(work, source)
        try:
            context[path] = source.read_bytes().decode("utf-8")
        except FileNotFoundError:
            context[path] = None
    contract = dict(task, tool=attempt["worker"], token_ceiling=attempt["cost"],
                    tokens_used=0)
    if isinstance(contract["acceptance"], list):
        contract["acceptance"] = json.dumps(contract["acceptance"], ensure_ascii=False)
    return subscription.execute(contract, context, instructions,
                                project_remaining=attempt["cost"], runner=runner,
                                retry=attempt.get("retry_context"), model=attempt.get("model"))


def execute(gate, project, head, task, attempt, base, control, dependencies,
            runner, active_skills):
    branch = "agentc/" + base.name
    try:
        with tempfile.TemporaryDirectory(dir=base.parent, prefix="work-") as tmp:
            root = Path(tmp)
            work = root / "tree"
            work.mkdir()
            # Never trust Git metadata writable by a worker.
            git(
                root,
                "clone",
                "--bare",
                "--no-local",
                "--single-branch",
                "--depth=1",
                str(project),
                "repo",
            )

            def tree(*args):
                return git(work, "--git-dir=../repo", "--work-tree=.", *args)

            tree("checkout", "-b", branch, head)
            for receipt in dependencies:
                patch = Path(receipt["patch"])
                if digest(patch.read_bytes()) != receipt["sha256"]:
                    raise ValueError("Stale input")
                if patch.stat().st_size:
                    try:
                        tree("apply", "--index", str(patch))
                    except subprocess.CalledProcessError as exc:
                        raise ValueError("Conflicting inputs") from exc
            baseline = tree("write-tree").decode().strip()
            # Exclude the factory's two known host links from the worker.
            aliases = {}
            for path in work.rglob("*"):
                if path.is_symlink():
                    relative = path.relative_to(work).as_posix()
                    if relative not in (".agents/skills/agentc", ".claude/skills/agentc") or str(path.readlink()) != "../../skills/agentc":
                        raise ValueError("Unsupported symlink")
                    aliases[path] = path.readlink()
                    path.unlink()
            (work / ".agentc-data").mkdir()
            if attempt["worker"] in subscription.COMMANDS:
                proposal = propose(task, attempt, work, runner, active_skills, project)
                result = {"status": proposal["status"], "tokens": proposal["tokens"]}
                if proposal.get("reason") in subscription.REJECTIONS:
                    result["diagnosis"] = "proposal " + proposal["reason"]
                if "reservation" in proposal:
                    result["reservation"] = proposal["reservation"]
                if proposal["status"] == "review":
                    proposal_path = root / "proposal.diff"
                    proposal_path.write_text(proposal["patch"])
                    tree("apply", "--whitespace=nowarn", str(proposal_path))
            else:
                result = isolation.run(
                    work,
                    ["/usr/bin/python3", "-I", "-S", "-c", attempt["code"]],
                    attempt.get("timeout", 10),
                    stop=control.exists,
                )
            if result["status"] == "stopped":
                result["status"] = "paused"
            if result.get("returncode") == 125:
                result.update(
                    status="infrastructure", diagnosis="sandbox launch failed"
                )
            if any(
                p.name == ".git"
                or p.is_symlink()
                or (p.is_file() and p.stat().st_nlink != 1)
                for p in work.rglob("*")
            ):
                raise ValueError("Unsafe output")
            for path, target in aliases.items():
                if path.exists() or not path.parent.is_dir():
                    raise ValueError("Host links changed")
                path.symlink_to(target)
            if tree("rev-parse", "HEAD").decode().strip() != head:
                raise ValueError("Wrong base")
            tree("add", "-f", "-A", "--", ":/", ":!/.agentc-data")
            names = (
                tree("diff", "--cached", "--no-renames", "--name-only", "-z", baseline)
                .decode()
                .split("\0")[:-1]
            )
            if (set(names) - set(task["paths"]) or
                    (result["status"] == "review" and set(names) != set(proposal["files"]))):
                raise ValueError("Outside scope")
            patch = tree(
                "diff", "--cached", "--no-renames", "--binary", "--no-ext-diff", baseline
            )
            path = base.with_suffix(".patch")
            path.write_bytes(patch)
            result.update(
                files=names, patch=str(path), sha256=digest(patch), branch=branch
            )
    except (ValueError, PermissionError, KeyError):
        result = {
            "status": "blocked",
            "diagnosis": "unsafe workspace or unauthorized output",
        }
    except (OSError, subprocess.SubprocessError):
        result = {"status": "infrastructure", "diagnosis": "workspace or launch failed"}
    status = result["status"]
    if status in ("failed", "timeout"):
        result["diagnosis"] = (
            "deadline exceeded"
            if status == "timeout"
            else f"worker exit {result['returncode']}"
        )
    result["audit"] = gate.record(
        "worker", status if status in ("failed", "passed", "timeout") else "blocked"
    )
    save(base.with_suffix(".json"), result)


def schedule(plan, tasks, state, allow_retry):
    ready = []
    occupied = set()
    paths = []
    left = plan["budget"] - state["used"]
    for key, t in tasks.items():
        row = state["tasks"][key]
        n = len(row["history"])
        if "approval" in row:
            continue
        if row["status"] != "pending" and not (
            allow_retry and row["status"] in ("failed", "timeout", "paused")
        ):
            continue
        if n >= min(3, len(t["attempts"])):
            continue
        if any(
            state["tasks"][dep]["status"] != "passed" for dep in t.get("depends", [])
        ):
            continue
        attempt = t["attempts"][n]
        cost = attempt["cost"] + attempt.get("review_cost", 0)
        if cost > left or row["used"] + cost > t["budget"]:
            row["status"] = "budget"
            continue
        resources = set(t.get("resources", []))
        files = list(map(Path, t["paths"]))
        if occupied & resources or any(
            a.is_relative_to(b) or b.is_relative_to(a) for a in files for b in paths
        ):
            continue
        ready.append(key)
        occupied.update(resources)
        paths.extend(files)
        left -= cost
        if len(ready) == plan["parallel"]:
            break
    return ready


def select_host(broker, row, task):
    """Advance only past a verified exhausted subscription, before sending any work."""
    choices = task["attempts"][:3]
    while len(row["history"]) < len(choices):
        n = len(row["history"])
        attempt = choices[n]
        reason = broker.preflight(attempt["worker"], attempt["cost"], attempt.get("model"))
        if reason == "ready":
            return {"allowed": True}
        if reason != "exhausted" or n + 1 == len(choices):
            return {"allowed": False, "reason": reason}
        row["history"].append(dict(worker=attempt["worker"], status="exhausted",
                                   cost=0, review_cost=0, tokens=0))
    return {"allowed": False, "reason": "attempt limit"}


def sync_ledger(broker, state, *, recover=False):
    """The JSON checkpoint mirrors reservations, never charges a second time."""
    report = broker.status()
    rows = state["tasks"]
    state["used"] = report["budget"]["spent"] + report["budget"]["held"]
    for row in rows.values():
        row["used"] = 0
    changed = False
    for item in report["reservations"]:
        row = rows.get(item["task"])
        if row is None:
            continue
        row["used"] += item["spent"] + item["held"]
        if item["revision"] != state["revision"] or item["attempt"] != len(row["history"]):
            continue
        entry = row["history"][-1]
        entry["reservation"] = item["id"]
        if item["outcome"] == "reconciled" and row["status"] == "unknown":
            row["status"] = "blocked"
            entry.update(status="blocked", tokens=item["spent"], diagnosis="usage reconciled")
        elif recover and item["state"] == "running" and row["status"] == "unknown":
            broker.settle(item["id"], "unknown", None)
        elif recover and item["state"] == "reserved" and row["status"] == "unknown":
            changed |= broker.release(item["id"])
        elif recover and item["state"] == "review" and row["status"] in (
                "blocked", "infrastructure", "unknown", "cancelled"):
            broker.abandon_review(item["id"])
            changed = True
        elif item["state"] == "released" and row["status"] == "unknown":
            row["status"] = "blocked"
            entry.update(status="blocked", tokens=0, diagnosis="reservation not consumed")
        elif item["state"] == "settled" and item["outcome"] in ("blocked", "candidate_lost"):
            if row["status"] == "unknown":
                row["status"] = "blocked"
                entry.update(status="blocked", tokens=item["spent"], diagnosis=item["outcome"])
        elif item["state"] == "unknown":
            row["status"] = "unknown"
    if changed:
        sync_ledger(broker, state)


def revision_for(project, plan):
    project = Path(project).resolve(strict=True)
    if not (project / ".git").is_dir():
        raise ValueError("Expected a standalone Git repository")
    head = git(project, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    return head, digest(json.dumps([head, plan], sort_keys=True).encode())


def runtime(args, *, runner=None, active_skills=None, review=None, broker=None):
    if broker is not None:
        if runner is not None:
            raise ValueError("Choose a broker or a runner")
        runner = broker.runner()
    if isinstance(runner, SubscriptionRunner) and isinstance(runner.broker, LocalBroker):
        broker = runner.broker
    plan = json.loads(Path(args.manifest).read_text())
    tasks = validate(plan)
    project = Path(args.project).resolve(strict=True)
    head, revision = revision_for(project, plan)
    if isinstance(runner, SubscriptionRunner) and runner.revision != revision:
        raise PermissionError("Subscription runner bound to another revision")
    state = {
        "revision": revision,
        "head": head,
        "used": 0,
        "wave": 0,
        "tasks": {k: {"status": "pending", "used": 0, "history": []} for k in tasks},
    }
    if args.action == "plan":
        return {
            "revision": revision,
            "head": head,
            "ready": schedule(plan, tasks, state, False),
        }
    gate = Policy(args.store, project)
    if broker is not None:
        if (broker.policy.vault != gate.vault or broker.actor != args.actor
                or broker.plan != plan or broker.revision != revision):
            raise PermissionError("Broker does not match project or plan")
        state["accounting"] = "broker"

    def approved():
        return gate.request(args.actor, "run", plan["id"], revision)["allowed"]

    if not approved():
        return {"status": "blocked"}
    design = DecisionStore(gate)
    directory = gate.vault / ("runtime-" + plan["id"])
    directory.mkdir(mode=0o700, exist_ok=True)
    checkpoint = directory / "state.json"
    with (gate.vault / "runtime.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            busy = False
        except BlockingIOError:
            busy = True
        if checkpoint.exists():
            state = json.loads(checkpoint.read_text())
            if state["revision"] != revision:
                return {"status": "revision changed"}
            if (state.get("accounting") == "broker") != (broker is not None):
                if args.action in ("run", "resume"):
                    raise PermissionError("Cannot change accounting on an existing run")
        rows = state["tasks"]
        if args.action in ("pause", "cancel"):
            if args.task not in rows:
                raise ValueError("Specify --task")
            marker = directory / args.task
            if not marker.exists() or marker.read_text() != "cancel":
                marker.write_text(args.action)

        def reconcile():
            for key, row in rows.items():
                if row["status"] == "running":
                    entry = row["history"][-1]
                    receipt = directory / (entry["job"] + ".json")
                    if receipt.exists():
                        entry.update(json.loads(receipt.read_text()))
                        row["status"] = entry["status"]
                        if len(row["history"]) >= 3 and row["status"] in (
                            "failed",
                            "timeout",
                            "paused",
                        ):
                            row["status"] = "escalated"
                    elif not busy and args.action in ("resume", "run", "status"):
                        row["status"] = "unknown"
                for record in row["history"]:
                    if "patch" in record:
                        path = Path(record["patch"])
                        if (
                            not path.exists()
                            or digest(path.read_bytes()) != record["sha256"]
                        ):
                            row["status"] = "unknown"
                control = directory / key
                if control.exists() and row["status"] not in (
                    "passed",
                    "running",
                    "unknown",
                    "blocked",
                    "escalated",
                    "infrastructure",
                ):
                    row["status"] = (
                        "cancelled" if control.read_text() == "cancel" else "paused"
                    )

            if broker is not None:
                sync_ledger(broker, state, recover=not busy)

        reconcile()
        if busy or args.action not in ("run", "resume"):
            return state
        # Check per-task grants independently even when a plan was approved.
        # Keep an invalid grant from occupying a parallel slot or reserving cost.
        state.pop("status", None)
        for row in rows.values():
            row.pop("approval", None)
        if review:
            for key, row in rows.items():
                if row["status"] != "review":
                    continue
                entry = row["history"][-1]
                verdict = review(key, entry["sha256"])
                measured = None
                if broker is not None and isinstance(verdict, dict):
                    measured = verdict.get("tokens")
                    verdict = verdict.get("verdict")
                if broker is not None and verdict in ("passed", "repair"):
                    if not broker.reviewed(entry["reservation"], verdict, measured,
                                           patch_sha256=entry["sha256"]):
                        row["status"] = "unknown"
                        continue
                if verdict == "passed":
                    row["status"] = "passed"
                elif verdict == "repair":
                    row["status"] = "failed" if len(row["history"]) < 3 else "escalated"
                    entry["diagnosis"] = "independent review failed"
        if broker is not None:
            sync_ledger(broker, state)
        retry = args.action == "resume"
        if retry:
            for key, row in rows.items():
                if row["status"] == "paused":
                    (directory / key).unlink(missing_ok=True)
        while not any(row["status"] == "unknown" for row in rows.values()):
            for key, row in rows.items():
                if row["status"] not in ("pending", "failed", "timeout", "paused"):
                    continue
                try:
                    task = tasks[key]
                    decision = design.check(args.actor, key, task)
                    if any(a["worker"] in subscription.COMMANDS for a in task["attempts"]):
                        if not quality.covers_task(gate, task):
                            decision = {"allowed": False, "reason": "missing sealed acceptance"}
                except (ValueError, AttributeError):
                    decision = {"allowed": False, "reason": "missing task inputs"}
                if (broker is not None and decision["allowed"]
                        and (row["status"] == "pending" or retry)
                        and all(rows[d]["status"] == "passed" for d in task.get("depends", []))):
                    decision = select_host(broker, row, task)
                if not decision["allowed"]:
                    row["approval"] = decision
                    state["status"] = "blocked"
            ready = schedule(plan, tasks, state, retry)
            if not ready or not approved():
                break
            retry = False
            state["wave"] += 1
            jobs = []
            for key in ready:
                row = rows[key]
                n = len(row["history"])
                attempt = tasks[key]["attempts"][n].copy()
                attempt.pop("retry_context", None)
                if n and attempt["worker"] in subscription.COMMANDS:
                    # Never forward private reviewer notes, patch content or checkpoint data.
                    reason = ("subscription exhausted" if row["history"][-1]["status"] == "exhausted"
                              else "independent review requested repair")
                    attempt["retry_context"] = dict(reason=reason, alternative=attempt["alternative"])
                job = f"{key}-{n + 1}"
                row["history"].append(
                    {
                        "job": job,
                        "wave": state["wave"],
                        "worker": attempt["worker"],
                        "cost": attempt["cost"],
                        "review_cost": attempt.get("review_cost", 0),
                        "alternative": attempt.get("alternative"),
                    }
                )
                row["status"] = "running"
                reserved = attempt["cost"] + attempt.get("review_cost", 0)
                if broker is None:
                    state["used"] += reserved
                    row["used"] += reserved
                jobs.append(
                    (
                        gate,
                        project,
                        head,
                        tasks[key],
                        attempt,
                        directory / job,
                        directory / key,
                        ancestors(tasks, rows, key),
                        runner.for_attempt(n + 1, attempt.get("timeout"))
                        if broker is not None else runner,
                        active_skills or {},
                    )
                )
            save(checkpoint, state)
            with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
                futures = [pool.submit(execute, *job) for job in jobs]
                for future in futures:
                    future.result()
            reconcile()
            save(checkpoint, state)
        save(checkpoint, state)
        return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("plan", "run", "status", "resume", "pause", "cancel")
    )
    for option in ("project", "store", "actor", "manifest"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--task")
    try:
        print(json.dumps(runtime(parser.parse_args())))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        parser.error("Invalid runtime input or workspace")
