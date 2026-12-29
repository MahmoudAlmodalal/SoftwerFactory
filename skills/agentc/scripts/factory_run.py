"""Local app build lifecycle. Checkpoints are observations, never execution instructions."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import fcntl
import json
import os
from threading import Lock
import time
from uuid import uuid4

import agentc
from customize import check
import resolver


def location(root, plan):
    folder = root / ".agentc" / "factory" / plan["id"]
    resolver.check_path(root, folder)
    return folder


@contextmanager
def lease(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("هذا البناء قيد التنفيذ حالياً") from None
        yield
    finally:
        os.close(fd)


def status(root, plan):
    folder = location(root, plan)
    checkpoint = folder / "run.json"
    resolver.check_path(root, checkpoint)
    if not checkpoint.exists():
        return {"status": "new", "events": []}
    check(checkpoint.is_file() and checkpoint.stat().st_size <= 128000,
          "Invalid build checkpoint")
    state = json.loads(checkpoint.read_text())
    check(isinstance(state, dict) and state.get("id") == plan["id"]
          and isinstance(state.get("events"), list), "Invalid build state")
    if state["status"] == "running":
        try:
            with lease(folder):
                # The process ended without writing a terminal event.
                state.update(status="failed", error="توقف البناء قبل اكتماله. يمكنك استئنافه.")
        except ValueError:
            pass
    return state


class Run:
    def __init__(self, folder, plan):
        self.folder = folder
        self.lock = Lock()
        self.events = []
        self.state = dict(id=plan["id"], run=uuid4().hex, started=time.time(),
                          status="running", events=self.events, total=len(plan["board"]["tasks"]))
        self.save(phase="preparation")

    def save(self, **changes):
        self.state.update(changes, updated=time.time())
        agentc.put(self.folder / "run.json", agentc.dump(self.state))

    def record(self, task, status):
        with self.lock:
            self.events.append(dict(task=task, status=status))
            self.save()

    def execute(self, tasks, worker, parallel):
        check(type(parallel) is int and 1 <= parallel <= 4, "Expected 1–4 parallel jobs")
        waiting = {t["id"]: t for t in tasks}
        check(len(waiting) == len(tasks), "Repeated task")
        done = set()
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            while waiting:
                ready = [t for t in waiting.values() if set(t["depends"]) <= done]
                check(ready, "Unresolved dependencies")
                writes = [p for t in ready for p in t["allowed_paths"]]
                check(len(writes) == len(set(writes)), "Conflicting generated files")
                self.save(phase="execution", wave=[t["id"] for t in ready])
                futures = {pool.submit(worker, t): t["id"] for t in ready}
                for job in as_completed(futures):
                    key = futures[job]
                    try:
                        self.record(key, job.result())
                    except Exception:
                        for other in futures:
                            other.cancel()
                        self.record(key, "failed")
                        raise
                    done.add(key)
                    del waiting[key]
        self.save(phase="validation", wave=[])


@contextmanager
def session(root, plan):
    folder = location(root, plan)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with lease(folder):
        run = Run(folder, plan)
        try:
            yield run
        except Exception as error:
            run.save(status="failed", error=str(error)[:400], finished=time.time())
            raise
        else:
            run.save(status="complete", phase="delivery", finished=time.time())
        finally:
            if run.state["status"] in ("complete", "failed"):
                archive(folder, run.state)


def history(root, plan):
    """Read bounded summaries. The project cannot grant itself approvals by editing them."""
    folder = location(root, plan) / "history"
    resolver.check_path(root, folder)
    if not folder.exists():
        return []
    rows = []
    for path in sorted(folder.glob("*.json"), reverse=True)[:30]:
        resolver.check_path(root, path)
        check(path.is_file() and path.stat().st_size <= 8192, "Invalid run summary")
        item = json.loads(path.read_text())
        check(isinstance(item, dict) and item.get("id") == plan["id"], "Mismatched history")
        rows.append(item)
    return rows


def archive(folder, state):
    path = folder / "history"
    resolver.check_path(folder, path)
    path.mkdir(mode=0o700, exist_ok=True)
    row = {key: state[key] for key in ("id", "run", "status", "phase", "started",
                                        "finished", "error", "sha256", "total") if key in state}
    row["retries"] = sum(e["status"] in ("retry", "rebuild") for e in state["events"])
    row["resumed"] = sum(e["status"] == "resumed" for e in state["events"])
    name = f"{time.time_ns()}-{row['run']}.json"
    agentc.put(path / name, agentc.dump(row))
