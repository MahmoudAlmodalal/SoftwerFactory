"""Studio workflow coordinator. Run state belongs to the operator's project vault."""

import fcntl
import json
import re
import secrets
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from types import SimpleNamespace

import agentc
import host_cli
import runtime
import studio_permissions
import subscription
import workflow
from customize import check
from design_gate import fingerprint
from policy import Policy, _reference


def _store(root, home):
    store = home / ".config/agentc/coordinator"
    check(
        store.resolve() == store and not store.is_relative_to(root),
        "Use private storage",
    )
    for path in (home / ".config", store.parent):
        path.mkdir(mode=0o700, exist_ok=True)
    return store


def proposal(vault, plan, task, revision, sha256):
    """Project a single operator receipt into a bounded, verified diff preview."""
    check(
        all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", key) for key in (plan, task)),
        "Invalid proposal reference",
    )
    folder = vault / ("runtime-" + plan)
    state, patch = folder / "state.json", folder / (task + "-1.patch")
    check(
        all(
            p.resolve() == p and p.is_file() and p.stat().st_nlink == 1
            for p in (state, patch)
        ),
        "Missing or linked proposal",
    )
    receipt = json.loads(state.read_text())
    (record,) = receipt["tasks"][task]["history"]
    raw = patch.read_bytes()
    check(
        receipt["revision"] == revision
        and record["job"] == task + "-1"
        and record["sha256"] == sha256 == runtime.digest(raw),
        "Stale patch",
    )
    return {
        "head": receipt["head"],
        "revision": revision,
        "sha256": sha256,
        "patch": raw[:65536].decode("utf8", "replace"),
        "truncated": len(raw) > 65536,
    }


def _route(node, attempt):
    if (
        node["kind"] != "agent"
        or attempt == 1
        or attempt - 1 > len(node.get("alternatives", []))
    ):
        return node
    route = node["alternatives"][attempt - 2]
    return dict(
        node,
        host=route["host"],
        prompt=route.get("prompt", node.get("prompt", "")),
        model=route.get("model"),
        agent=route.get("agent"),
        agentPermissions=route.get("agentPermissions", {}),
    )


def plan_id(run, revision, attempt, node, objective):
    return "studio-" + fingerprint([run, revision, attempt, node, objective])[:32]


def _scope(node, context):
    objective = "\n".join([node["prompt"], *context["messages"]])
    return {
        "manifest": f"studio-{node['id']}.json",
        "plan": plan_id(
            context["run"], context.get("revision"), context["attempt"], node, objective
        ),
        "task": node["id"],
        "objective": objective,
        "paths": node["paths"],
        "host": node["host"],
        "actor": "studio",
        "contextRevision": context.get("revision"),
        "skills": node.get("skills", []),
        "head": context.get("head"),
        "model": node.get("model") or None,
        "tokens": node["tokens"],
    }


def _check_grants(policy, root, scope, plan, revision):
    # A status request must not create approval audit entries or expire leases.
    with policy._connect() as db:
        cfg = db.execute("SELECT owner,version FROM config").fetchone()
        if not cfg or cfg[0] != scope["actor"] or not db.execute(
            "SELECT 1 FROM grants WHERE scope=?",
            (_reference(scope["actor"], "run", plan["id"], revision, *cfg),),
        ).fetchone():
            return "missing_run_approval"
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='broker_schema'"
        ).fetchone() or db.execute("SELECT version FROM broker_schema").fetchone() != (2,):
            return "missing_broker_approval"
    broker = host_cli.configured(policy, root, scope["actor"], plan, revision)
    with policy._connect() as db:
        db.row_factory = sqlite3.Row
        if not broker._authorized(db, broker.tasks[scope["task"]]):
            return "missing_broker_approval"
    return "ready"


def _guarded(root, store, policy, scope, *, inspect_only):
    manifest = policy.vault / scope["manifest"]
    code = "invalid_manifest"
    try:
        if not manifest.exists() and not manifest.is_symlink():
            return "missing_manifest", None
        plan = host_cli._private_json(manifest)
        tasks = runtime.validate(plan)
        code = "scope_mismatch"
        task = tasks[scope["task"]]
        (attempt,) = task["attempts"]
        pins = task.get("skill_pins", {})
        check(
            plan["id"] == scope["plan"]
            and len(tasks) == 1
            and task["objective"] == scope["objective"]
            and task["paths"] == scope["paths"]
            and task["skills"] == scope["skills"]
            and isinstance(pins, dict)
            and set(pins) == set(scope["skills"])
            and all(re.fullmatch("[0-9a-f]{64}", value) for value in pins.values())
            and attempt["worker"] in subscription.COMMANDS
            and attempt["worker"] == scope["host"]
            and attempt.get("model") == scope["model"]
            and attempt["cost"] + attempt.get("review_cost", 0) <= scope["tokens"],
            "Expected exact guarded task",
        )
        code = "checkout_changed"
        head, revision = runtime.revision_for(root, plan)
        check(scope["head"] == head, "Checkout has changed")
        code = "missing_coordinator"
        if inspect_only:
            scope.update(skillPins=pins, cost=attempt["cost"], reviewCost=attempt.get("review_cost", 0))
            return _check_grants(policy, root, scope, plan, revision), None
        args = SimpleNamespace(
            project=root, store=store, manifest=manifest, actor=scope["actor"], action="run",
        )
        try:
            broker = host_cli._approved(args)
        except PermissionError as exc:
            if str(exc) == "Missing run approval":
                code = "missing_run_approval"
            elif str(exc) == "Missing current task or broker authorization":
                code = "missing_broker_approval"
            return code, None
        check(
            broker and broker.plan == plan and broker.revision == revision,
            "Guarded broker required",
        )
        return "ready", (args, broker)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError, sqlite3.Error):
        return code, None


def execute(root, home, node, context):
    """Dispatch a reserved step to its constrained adapter."""
    if node["kind"] == "check":
        import studio_quality

        report = studio_quality.execute(root, home, node, context)
        status = {"passed": "success", "failed": "failure", "unavailable": "unknown"}[
            report["status"]
        ]
        return {"status": status, "used": 0, "output": report}
    if node["kind"] == "github":
        import studio_github

        return studio_github.execute(root, home, node, context)
    if node["kind"] != "agent":
        import studio_elements

        return studio_elements.execute(root, home, node, context)
    node = _route(node, context["attempt"])
    key = node["id"]
    store = _store(root, home)
    scope = _scope(node, context)
    code, dispatch = _guarded(root, store, Policy(store, root), scope, inspect_only=False)
    if not dispatch:
        return {
            "status": "pending",
            "output": dict(scope, reason="host approval required", code=code),
            "used": 0,
        }
    args, broker = dispatch
    report = host_cli._dispatch(args, broker)
    row = report.get("tasks", {}).get(key, {})
    status = row.get("state", report["state"])
    outcome = {
        "passed": "success",
        "unknown": "unknown",
        "review": "pending",
        "blocked": "pending",
        "pending": "pending",
    }.get(status, "failure")
    if status in ("passed", "review"):
        scope.update(
            proposal(
                args.manifest.parent, scope["plan"], key, broker.revision, row["sha256"]
            )
        )
        if status == "passed":
            check(
                broker.review_verdict(key, row["sha256"]) == "passed",
                "Missing independent review",
            )
    elif status == "blocked" and row.get("used"):
        outcome = "failure"
    output = dict(scope, reason=status)
    if row.get("rejected"):
        output["rejected"] = row["rejected"]
    return {
        "status": outcome,
        "output": output,
        "used": row.get("used", 0),
    }


def _event(run, kind, node="", detail=""):
    run["events"].append(
        {"time": time.time(), "type": kind, "node": node, "detail": detail}
    )
    run["revision"] = fingerprint([run["id"], len(run["events"])])


def _message(run, data):
    text, targets = data["text"], data["targets"]
    check(
        isinstance(text, str) and text.strip() and len(text) <= 4096, "Invalid message"
    )
    agents = {
        n.get("agent") or n["id"]
        for n in run["graph"]["nodes"]
        if n["kind"] == "agent" or n.get("agent")
    }
    check(
        isinstance(targets, list) and targets and set(targets) <= agents,
        "Select recipients from the run",
    )
    mentions = re.findall(r"(?<!\w)@([\w-]+)", text)
    check(set(mentions) <= set(targets), "Select every mentioned recipient")
    run["messages"].append(
        {
            "time": time.time(),
            "text": text,
            "targets": targets,
            "delivery": {who: "pending" for who in targets},
            "mentions": mentions,
            "simulation": run["simulation"],
        }
    )
    _event(run, "message")


def _snapshot(root, home, token):
    import studio_simulation
    from studio_api import Workspace

    with agentc.project_lock(root):
        state = Workspace(root, home).state()
        check(not state["draft"] and state["saved"], "Save the workflow before running")
        doc = state["saved"]
        preview = studio_simulation.preview(root, home, doc)
        check(token == preview["simulation"], "Review a fresh simulation")
        check(not preview["blockers"], "Resolve simulation blockers first")
        graph = preview["graph"]
        check(
            type(graph["parallel"]) is int and 1 <= graph["parallel"] <= 8,
            "Expected parallelism from 1 to 8",
        )
        return {
            "graph": graph,
            "simulation": token,
            "budget": preview["budget"],
            "_studio": doc["studio"],
            "authorized": False,
            "states": {
                node["id"]: {"status": "pending", "attempt": 0}
                for node in graph["nodes"]
            },
        }


def _job(root, home, run, node, inputs):
    studio = run["_studio"]
    key = node["id"]
    row = run["states"][key]
    attempt = row["attempt"] + 1
    node = _route(node, attempt)
    effects = list(node.get("effects", []))
    if node["kind"] in ("cli", "mcp", "api"):
        import studio_elements

        try:
            pin, connector = studio_elements.connector(root, home, node)
        except (KeyError, TypeError, OSError, ValueError):
            pin = None
        if pin != node["pin"]:
            row.update(status="waiting", reason="connector changed")
            _event(run, "waiting", key, row["reason"])
            return None
        effects.extend(connector.get("effects", []))
    cap = node["tokens"]
    if run["used"] + run["reserved"] - row.get("reserved", 0) + cap > run["budget"]:
        row.update(status="waiting", reason="budget")
        _event(run, "budget", key)
        return None
    scopes = {
        "project": studio.get("permissions"),
        "agent": node.get("agentPermissions"),
        "stage": node.get("permissions"),
        "element": node.get("elementPermissions"),
    }
    # Messages are append-only. Capture exact positions before asynchronous dispatch.
    positions = [
        i
        for i, m in enumerate(run["messages"])
        if (node.get("agent") or key) in m["targets"]
        and m["simulation"] == run["simulation"]
    ]
    messages = [run["messages"][i]["text"] for i in positions]
    if row.get("review"):
        messages = row["instructions"]
        positions = row.get("messagePositions", [])
    revision = fingerprint(
        [run["simulation"], run.get("recheck"), node, inputs, messages]
    )
    context = dict(
        run=run["id"],
        revision=revision,
        attempt=attempt,
        inputs=inputs,
        studio=studio,
        messages=messages,
        checks=studio.get("checks", []),
        head=run["graph"].get("head"),
        **scopes,
    )
    if node["kind"] == "check":
        if node.get("phase", "pre") == "pre" and context["head"]:
            context["sha"] = context["head"]
        for parent in run["graph"]["nodes"]:
            source = parent["id"]
            if (
                source in inputs
                and parent["kind"] == "github"
                and parent["github"]["operation"] in ("verify", "merge")
                and run["states"][source]["status"] == "success"
            ):
                context.update(github=inputs[source], sha=inputs[source].get("sha"))
    target = key + (":" + node["connector"] if node.get("connector") else "")
    if node["kind"] == "agent":
        target = f"{key} · {node.get('agent') or key} · {node['host']} · {node.get('model') or 'default'} · {cap}"
    if node["kind"] != "github":  # GitHub binds its own operation and nested effects.
        consent = studio_permissions.authorize(
            root,
            home,
            operation=node["kind"],
            target=target,
            revision=revision,
            run=run["id"],
            effects=effects,
            **scopes,
        )
        if not consent["allowed"]:
            row.update(
                status="waiting", approval=consent["id"], reason=consent["reason"]
            )
            _event(run, consent["reason"], key)
            return None
    run["reserved"] += cap - row.get("reserved", 0)
    row.update(status="running", attempt=attempt, reserved=cap)
    if node["kind"] == "agent":
        row["instructions"] = messages
        row["messagePositions"] = positions
        recipient = node.get("agent") or key
        for i in positions:
            delivery = run["messages"][i].setdefault("delivery", {})
            if delivery.get(recipient) != "submitted":
                delivery[recipient] = "prepared"
        row.update(
            host=node["host"], model=node.get("model"), agent=node.get("agent") or key
        )
    _event(run, "running", key)
    return node, context


def _advance(root, home, run):
    graph, states = run["graph"], run["states"]
    if any(row["status"] == "unknown" for row in states.values()):
        if run.get("status") in ("paused", "stopped"):
            run["_interrupted"] = run["status"]
        run["status"] = "unknown"
        return
    if "_interrupted" in run:
        run["status"] = run.pop("_interrupted")
        return
    if any(
        row.get("reconciled") and row["status"] == "failure" for row in states.values()
    ):
        run["status"] = "failure"
        _event(run, "failure")
        return
    if not run["authorized"]:
        consent = studio_permissions.authorize(
            root,
            home,
            operation="run",
            target=root.name,
            revision=run.get("recheck", run["simulation"]),
            element={"run": "each"} if run.get("recheck") else None,
            run=run["id"],
            project=run["_studio"].get("permissions"),
        )
        if not consent["allowed"]:
            run.update(
                approval=consent["id"], status="waiting", reason=consent["reason"]
            )
            _event(run, consent["reason"])
            return
        run.pop("approval", None)
        run.pop("reason", None)
        run["authorized"] = True
        _event(run, "approved")
    nodes = {node["id"]: node for node in graph["nodes"]}
    while True:
        outputs = {
            k: r["output"]
            for k, r in states.items()
            if "output" in r
            and r["status"] in ("success", "failure")
            and nodes[k]["kind"] != "agent"
        }
        facts = {**graph["facts"], **outputs}
        plan = workflow.advance(graph, states, facts)
        if plan["reset"]:
            if any(
                nodes[k]["kind"] in ("github", "api", "cli", "mcp")
                or states[k].get("reconciled")
                for k in plan["reset"]
            ):
                run["status"] = "failure"
                _event(
                    run,
                    "failure",
                    detail="External operations require a new reviewed run",
                )
                return
            for key in plan["reset"]:
                row = states[key]
                states[key] = {
                    "status": "pending",
                    "attempt": row["attempt"],
                    "used": row.get("used", 0),
                }
                _event(run, "repair", key)
            continue
        if plan["failed"] and graph["failure"] == "stop":
            run["status"] = "failure"
            _event(run, "failure", plan["failed"][0])
            return
        for key in plan["skipped"]:
            states[key]["status"] = "skipped"
            _event(run, "skipped", key)
        jobs = []
        for key in plan["ready"]:
            node, row = nodes[key], states[key]
            if node["kind"] in ("approval", "review", "condition"):
                if node["kind"] == "condition":
                    status = (
                        "success"
                        if workflow.evaluate(node["when"], facts)
                        else "failure"
                    )
                else:
                    status = "waiting"
                    row["gate"] = True
                    if node["kind"] == "review":
                        parents = [
                            states[e["source"]]
                            for e in graph["edges"]
                            if e["target"] == key and not e.get("repair")
                        ]
                        row["review"] = {
                            "id": f"studio-review-{run['id']}-{key}",
                            "revision": fingerprint(
                                [
                                    run["simulation"],
                                    run["revision"],
                                    key,
                                    row["attempt"] + 1,
                                    parents,
                                ]
                            ),
                        }
                row.update(status=status, attempt=row["attempt"] + 1)
                _event(run, status, key)
            else:
                inputs = {
                    e["source"]: outputs[e["source"]]
                    for e in graph["edges"]
                    if e["target"] == key
                    and e["source"] in outputs
                    and not e.get("repair")
                }
                job = _job(root, home, run, node, inputs)
                if job:
                    jobs.append(job)
                    if len(jobs) == graph["parallel"]:
                        break
        if jobs:
            run["status"] = "running"
            return jobs
        if plan["ready"]:
            continue
        if any(r["status"] == "waiting" for r in states.values()):
            run["status"] = "waiting"
        else:
            run["status"] = "failure" if plan["failed"] else "success"
            _event(run, run["status"])
        return


def _settle(run, node, future):
    key = node["id"]
    row = run["states"][key]
    try:
        result = future.result()
        used = result["used"]
        status = result["status"]
        check(status in ("pending", "success", "failure", "unknown"), "Invalid result")
        check(type(used) is int and 0 <= used <= row["reserved"], "Invalid usage")
        json.dumps(result["output"], allow_nan=False, ensure_ascii=False).encode()
        row.update(status=status, output=result["output"])
        if node["kind"] == "agent" and result["output"].get("reason") in (
            "passed",
            "review",
        ):
            recipient = node.get("agent") or key
            for i in row.get("messagePositions", []):
                run["messages"][i]["delivery"][recipient] = "submitted"
    except Exception:  # noqa: BLE001 - any worker exception leaves its reservation unresolved
        status = row["status"] = "unknown"
    if status == "pending":
        row.update(status="waiting", attempt=row["attempt"] - 1)
        if "permission" in result:
            row["approval"] = result["permission"]["id"]
        if used == 0 and not row.get("review"):
            run["reserved"] -= row.pop("reserved")
        else:
            row["review"] = True
    elif status != "unknown":
        run["used"] += used
        run["reserved"] -= row.pop("reserved")
        row["used"] = row.get("used", 0) + used
    _event(run, row["status"], key)
    if status != "failure" or run["status"] == "stopped":
        return
    if node.get("failure") == "manual" and run["status"] == "running":
        run["status"] = "paused"
        _event(run, "paused", key, "Review this failure before continuing")
    elif (
        node.get("failure") == "retry"
        and node["kind"] in ("agent", "code", "check")
        and row["attempt"] < node["attempts"]
    ):
        row.update(status="pending", review=False)
        _event(run, "retry", key)


def _worker(root, home, path, jobs, lease):
    with lease, ThreadPoolExecutor(max_workers=8) as pool:
        while jobs:
            pending = {
                pool.submit(execute, root, home, node, context): node
                for node, context in jobs
            }
            for future in as_completed(pending):
                node = pending.pop(future)
                with agentc.project_lock(path.parent):
                    run = json.loads(path.read_text())
                    _settle(run, node, future)
                    if not pending:
                        if run["status"] == "running" or any(
                            row["status"] == "unknown" for row in run["states"].values()
                        ):
                            jobs = _advance(root, home, run)
                        else:
                            jobs = None
                        if not jobs:
                            lease.close()
                    agentc.put(path, agentc.dump(run))


def _public(run):
    return {k: v for k, v in run.items() if not k.startswith("_")}


def _load(path):
    run = json.loads(path.read_text())
    running = [k for k, r in run["states"].items() if r["status"] == "running"]
    if not running and run["status"] != "running":
        return run
    # A lost process leaves a checkpoint with a reservation but no live lease.
    with path.with_suffix(".lock").open("a") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return run
        for key in running:
            run["states"][key]["status"] = "unknown"
            _event(run, "interrupted", key)
        if run["status"] in ("paused", "stopped"):
            run["_interrupted"] = run["status"]
        run["status"] = "unknown" if running else "paused"
        agentc.put(path, agentc.dump(run))
    return run


def _decide(run, data, policy):
    check(data.get("revision") == run["revision"], "Stale decision")
    key, decision = data["node"], data["decision"]
    row = run["states"][key]
    if row["status"] == "unknown":
        kind = next(n["kind"] for n in run["graph"]["nodes"] if n["id"] == key)
        check(
            decision == "failure"
            or (decision == "success" and kind not in ("agent", "check", "github")),
            "Reconcile against independent evidence",
        )
        row.update(status=decision, reconciled=True)
        run["used"] += row["reserved"]
        row["used"] = row.get("used", 0) + row["reserved"]
        run["reserved"] -= row.pop("reserved")
    else:
        check(
            run["status"] == "waiting"
            and row["status"] == "waiting"
            and row.get("gate")
            and decision in ("approve", "reject"),
            "No matching decision",
        )
        if decision == "approve" and isinstance(row.get("review"), dict):
            from design_gate import DecisionStore

            gate = row["review"]
            record = DecisionStore(policy).findings(gate["id"], gate["revision"])
            check(
                record
                and record["reviewer"].casefold() != "studio"
                and policy.request(
                    "studio", "architecture", gate["id"], fingerprint(record)
                )["allowed"],
                "Independent review and approval required for this exact attempt",
            )
            row["evidence"] = fingerprint(record)
        row["status"] = "success" if decision == "approve" else "failure"
    _event(run, decision, key)


def _change(root, home, run, data, preview):
    check(
        run["status"] == "paused" and data.get("revision") == run["revision"],
        "Pause and review the current run first",
    )
    updated = _snapshot(root, home, data["simulation"])
    check(updated["budget"] >= run["used"], "Budget below usage")
    before, after = run["graph"], updated["graph"]
    previous = {n["id"]: n for n in before["nodes"]}
    proposed = {n["id"]: n for n in after["nodes"]}

    def scope(snapshot, node):
        if node is None:
            return None
        graph = snapshot["graph"]
        incoming = [e for e in graph["edges"] if e["target"] == node["id"]]
        configs = {"check": "checks", "github": "github", "condition": "facts"}
        config = configs.get(node["kind"])
        return fingerprint(
            [
                node,
                incoming,
                graph.get("head"),
                graph["facts"]
                if config == "facts"
                else snapshot["_studio"].get(config),
            ]
        )

    changed = {
        k
        for k in previous.keys() | proposed.keys()
        if scope(run, previous.get(k)) != scope(updated, proposed.get(k))
    }
    edges = before["edges"] + after["edges"]
    while children := {e["target"] for e in edges if e["source"] in changed} - changed:
        changed.update(children)
    affected, blocked = [], []
    for key, row in run["states"].items():
        check(
            row["status"] not in ("running", "unknown") and not row.get("reserved"),
            "Reconcile outstanding work first",
        )
        if row["status"] in ("success", "failure", "skipped") or row.get("used"):
            if key in changed:
                affected.append(key)
                if row["status"] != "skipped" and previous[key]["kind"] in (
                    "api",
                    "github",
                    "cli",
                    "mcp",
                ):
                    blocked.append(key)
            else:
                updated["states"][key] = row
    if preview:
        return {"affected": affected, "blocked": blocked}
    check(
        not blocked and data.get("recheck", []) == affected,
        "Confirm all affected steps without replaying external actions",
    )
    if affected:
        run["recheck"] = fingerprint([updated["simulation"], run["revision"], affected])
        _event(run, "recheck", detail=", ".join(affected))
    elif run.get("recheck"):
        run["recheck"] = fingerprint([updated["simulation"], run["revision"]])
    run.pop("approval", None)
    run.pop("reason", None)
    run.update(updated)
    _event(run, "change", detail=run["simulation"])


def request(root, home, action, data):
    policy = Policy(_store(root, home), root)
    vault = policy.vault
    with agentc.project_lock(vault):
        files = {p.stem[4:]: p for p in sorted(vault.glob("run-*.json"), reverse=True)}
        if action == "run.list":
            rows = []
            for path in files.values():
                run = _load(path)
                row = {k: run[k] for k in ("id", "status", "revision")}
                nodes = run["graph"]["nodes"]
                if len(nodes) == 1 and nodes[0].get("id") == "guided-task":
                    row["title"] = str(nodes[0].get("prompt", "")).strip()[:90]
                rows.append(row)
            return rows
        if action == "run.start":
            check(data.get("simulation"), "Simulate the saved workflow first")
            if files:
                last = _load(next(iter(files.values())))
                check(
                    last["status"] in ("success", "failure", "stopped")
                    and all(
                        r["status"] not in ("running", "unknown")
                        for r in last["states"].values()
                    ),
                    "Finish or stop the current workflow first",
                )
            run = dict(
                id=f"{time.time_ns()}-{secrets.token_hex(6)}",
                used=0,
                reserved=0,
                events=[],
                messages=[],
                **_snapshot(root, home, data["simulation"]),
            )
            _event(run, "start")
            path = vault / ("run-" + run["id"] + ".json")
        else:
            key = data.get("id")
            if action == "run.status" and not key:
                if not files:
                    return {}
                key = next(iter(files))
            check(key in files, "Unknown workflow run")
            path = files[key]
            run = _load(path)
            if action == "run.status":
                return _public(run)
            check(key == next(iter(files)), "Historical runs are read-only")
            if action == "run.authorization":
                check(data.get("revision") == run["revision"], "Stale authorization request")
                key = data["node"]
                row = run["states"][key]
                output = row.get("output", {})
                check(row["status"] == "waiting" and output.get("reason") == "host approval required",
                      "No pending host request")
                node = next(n for n in run["graph"]["nodes"] if n["id"] == key)
                node = _route(node, row["attempt"] + 1)
                messages = [m["text"] for m in run["messages"]
                            if (node.get("agent") or key) in m["targets"]
                            and m["simulation"] == run["simulation"]]
                if messages != row.get("instructions", []):
                    return dict(scope={}, code="scope_changed", ready=False)
                scope = {k: v for k, v in output.items() if k not in ("reason", "code")}
                code, _ = _guarded(root, _store(root, home), policy, scope, inspect_only=True)
                return dict(scope=scope, code=code, ready=code == "ready")
            if action in ("run.change", "run.impact"):
                impact = _change(root, home, run, data, action == "run.impact")
                if impact is not None:
                    return impact
                agentc.put(path, agentc.dump(run))
                return _public(run)
            if action == "run.message":
                check(
                    run["status"] in ("running", "waiting", "paused"), "Run is closed"
                )
                _message(run, data)
                agentc.put(path, agentc.dump(run))
                return _public(run)
            if action in ("run.pause", "run.stop"):
                check(
                    run["status"] in ("running", "waiting", "paused"),
                    "Run cannot be interrupted",
                )
                run["status"] = "paused" if action == "run.pause" else "stopped"
                _event(run, run["status"])
                agentc.put(path, agentc.dump(run))
                return _public(run)
            if action == "run.retry":
                check(
                    run["status"] == "paused"
                    and run["revision"] == data.get("revision")
                    and not any(
                        r["status"] == "running" for r in run["states"].values()
                    ),
                    "Pause and review the current run",
                )
                key = data["node"]
                node = next((n for n in run["graph"]["nodes"] if n["id"] == key), None)
                row = run["states"].get(key)
                check(
                    node
                    and row
                    and node["kind"] in ("agent", "code", "check")
                    and row["status"] == "failure"
                    and node.get("failure") == "manual"
                    and not row.get("reconciled")
                    and row["attempt"] < node["attempts"],
                    "No retry available",
                )
                row.update(status="pending", review=False)
                _event(run, "retry", key)
            elif action == "run.decide":
                check(run["status"] in ("unknown", "waiting"), "Run is not waiting")
                _decide(run, data, policy)
            elif action == "run.resume":
                if "revision" in data:
                    check(data["revision"] == run["revision"], "Stale run revision")
                check(
                    run["status"] in ("waiting", "paused")
                    and not any(
                        r["status"] == "running" for r in run["states"].values()
                    ),
                    "Run is not waiting",
                )
                for row in run["states"].values():
                    if row["status"] == "waiting" and not row.get("gate"):
                        row["status"] = "pending"
                        row.pop("approval", None)
                        row.pop("reason", None)
            else:
                raise ValueError("Unknown run action")
        jobs = _advance(root, home, run)
        agentc.put(path, agentc.dump(run))
        if jobs:
            lease = path.with_suffix(".lock").open("a")
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            threading.Thread(
                target=_worker, args=(root, home, path, jobs, lease), daemon=True
            ).start()
        return _public(run)
