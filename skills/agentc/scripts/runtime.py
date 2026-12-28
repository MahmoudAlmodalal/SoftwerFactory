"""Local, pre-approved Python fixtures in disposable credential-free Git worktrees."""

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
                or not positive(a.get("timeout", 10))
                or a.get("timeout", 10) > 300
            ):
                raise ValueError("Invalid attempt limits")
            if not all(
                isinstance(a[k], str) and a[k].strip() for k in ("worker", "code")
            ) or (i and (not a.get("alternative") or a["code"] in seen)):
                raise ValueError("Supply distinct approved alternatives")
            seen.add(a["code"])
    done = set()
    while len(done) < len(tasks):
        batch = {
            k for k, t in tasks.items() if set(t.get("depends", [])) <= done
        } - done
        if not batch:
            raise ValueError("Dependency cycle or unknown task")
        done.update(batch)
    return tasks


def execute(gate, project, head, task, attempt, base, control):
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
                return git(root, "--git-dir=repo", "--work-tree=tree", *args)

            tree("checkout", "-b", branch, head)
            if any(p.is_symlink() for p in work.rglob("*")):
                raise ValueError("Unsupported symlink")
            (work / ".agentc-data").mkdir()
            result = isolation.run(
                work,
                ["/usr/bin/python3", "-I", "-S", "-c", attempt["code"]],
                attempt.get("timeout", 10),
                stop=control.exists,
            )
            if result["status"] == "stopped":
                result["status"] = "paused"
            if result["returncode"] == 125:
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
            if tree("rev-parse", "HEAD").decode().strip() != head:
                raise ValueError("Wrong base")
            tree("add", "-f", "-A", "--", ":/", ":!/.agentc-data")
            names = (
                tree("diff", "--cached", "--no-renames", "--name-only", "-z")
                .decode()
                .split("\0")[:-1]
            )
            if set(names) - set(task["paths"]):
                raise ValueError("Outside scope")
            patch = tree(
                "diff", "--cached", "--no-renames", "--binary", "--no-ext-diff"
            )
            path = base.with_suffix(".patch")
            path.write_bytes(patch)
            result.update(
                files=names, patch=str(path), sha256=digest(patch), branch=branch
            )
    except ValueError:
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
        cost = t["attempts"][n]["cost"]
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


def runtime(args):
    plan = json.loads(Path(args.manifest).read_text())
    tasks = validate(plan)
    project = Path(args.project).resolve(strict=True)
    if not (project / ".git").is_dir():
        raise ValueError("Expected a standalone Git repository")
    head = git(project, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    revision = digest(json.dumps([head, plan], sort_keys=True).encode())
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

        reconcile()
        if busy or args.action not in ("run", "resume"):
            return state
        # Check per-task grants independently even when a plan was approved.
        # Keep an invalid grant from occupying a parallel slot or reserving cost.
        state.pop("status", None)
        for row in rows.values():
            row.pop("approval", None)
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
                    decision = design.check(args.actor, key, tasks[key])
                except (ValueError, AttributeError):
                    decision = {"allowed": False, "reason": "missing task inputs"}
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
                attempt = tasks[key]["attempts"][n]
                job = f"{key}-{n + 1}"
                row["history"].append(
                    {
                        "job": job,
                        "wave": state["wave"],
                        "worker": attempt["worker"],
                        "cost": attempt["cost"],
                        "alternative": attempt.get("alternative"),
                    }
                )
                row["status"] = "running"
                state["used"] += attempt["cost"]
                row["used"] += attempt["cost"]
                jobs.append(
                    (
                        gate,
                        project,
                        head,
                        tasks[key],
                        attempt,
                        directory / job,
                        directory / key,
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
