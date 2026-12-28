"""Operator-only entry points. Never approve work or execute a backend from the manifest."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import runtime
from broker import LocalBroker, _arabic
from guard import LocalGuard
from policy import Policy
from subscription import COMMANDS, ambiguous_billing
from subscription_runner import Host


def _private_json(path):
    if (not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1
            or path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o077):
        raise PermissionError("Expected private operator configuration")
    return json.loads(path.read_text())


def configured(policy, project, actor, plan, revision):
    """Load pins for operator review. Only the trusted coordinator may call approve()."""
    config = _private_json(policy.vault / "hosts.json")
    if set(config) != {"hosts", "guard"} or set(config["hosts"]) - COMMANDS.keys():
        raise ValueError("Invalid coordinator configuration")
    guard = LocalGuard(**config["guard"])
    hosts = {}
    for name, data in config["hosts"].items():
        hosts[name] = Host(**dict(data, binary=Path(data["binary"]), profile=Path(data["profile"])))
    project = Path(project).resolve(strict=True)
    paths = [Path(config["guard"]["executable"])]
    for host in hosts.values():
        paths.extend((host.binary, host.profile))
    if any(not p.is_absolute() or p.resolve() != p or p.is_relative_to(project) for p in paths):
        raise PermissionError("Keep enforcement outside the project")
    return LocalBroker(policy, actor, plan, revision, hosts, guard)


def _approved(args):
    plan = json.loads(args.manifest.read_text())
    runtime.validate(plan)
    policy = Policy(args.store, args.project)
    _, revision = runtime.revision_for(args.project, plan)
    if not policy.request(args.actor, "run", plan["id"], revision)["allowed"]:
        raise PermissionError("Missing run approval")
    if args.action == "resume":
        state = policy.vault / ("runtime-" + plan["id"]) / "state.json"
        if not state.is_file():
            raise PermissionError("Missing checkpoint")
    if plan["tasks"][0]["attempts"][0]["worker"] not in COMMANDS:
        return None  # validate() enforces a homogeneous, offline fixture plan.
    broker = configured(policy, args.project, args.actor, plan, revision)
    # Check the *actual* binding before even invoking the inspect endpoint.
    if not broker.authorized():
        raise PermissionError("Missing current task or broker authorization")
    return broker


def status(broker=None):
    hosts = {name: dict(installed=bool(shutil.which(name)), checks=[]) for name in COMMANDS}
    if broker is None:
        return dict(ready=False, reason="missing_enforcement", hosts=hosts,
                    ambiguous_billing=ambiguous_billing())
    if ambiguous_billing():
        return dict(ready=False, reason="ambiguous_billing", hosts=hosts)
    scopes = {(a["worker"], a["cost"]) for task in broker.tasks.values()
              for a in task["attempts"][:3]}
    for name, tokens in sorted(scopes):
        reason = broker.preflight(name, tokens)
        hosts[name]["checks"].append(dict(ceiling=tokens, reason=reason))
    return dict(ready=all(check["reason"] == "ready" for h in hosts.values()
                          for check in h["checks"]),
                hosts=hosts, budget=broker.status()["budget"])


def _dispatch(args, broker):
    options = {}
    if broker is not None:
        if ambiguous_billing():
            return dict(state="blocked", reason="ambiguous_billing")
        if any(t.get("skills") for t in broker.tasks.values()):
            discovery = _private_json(broker.policy.vault / "discovery.json")
            options["active_skills"] = runtime.ActiveSkills(discovery, Path.home())
        options["review"] = broker.review_verdict
    state = runtime.runtime(args, broker=broker, **options)
    # Omit arbitrary job metadata, worktree paths, host replies and profile identifiers.
    tasks = {}
    for key, row in state.get("tasks", {}).items():
        item = dict(state=row["status"], used=row["used"], attempt=len(row["history"]))
        if row.get("approval"):
            item["reason"] = row["approval"].get("reason", "approval_required")
        if row["history"] and "sha256" in row["history"][-1]:
            item["sha256"] = row["history"][-1]["sha256"]
        tasks[key] = item
    report = dict(state=state.get("status", "passed"), tasks=tasks, used=state.get("used", 0))
    if "status" not in state:
        outcomes = {v["state"] for v in tasks.values()}
        if outcomes - {"passed", "review", "pending"} or ("pending" in outcomes and "review" not in outcomes):
            report["state"] = "blocked"
        elif "review" in outcomes:
            report["state"] = "review"
    if broker is not None:
        report["budget"] = broker.status()["budget"]
    return report


def main(argv):
    parser = argparse.ArgumentParser(prog="agentc")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("hosts", "run", "resume"):
        command = commands.add_parser(name)
        if name == "hosts":
            command.add_argument("report", choices=("status",))
        for option in ("project", "manifest", "store", "actor"):
            command.add_argument("--" + option, required=name != "hosts",
                                 type=str if option == "actor" else Path)
        command.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "hosts":
            scope = [args.project, args.manifest, args.store, args.actor]
            if any(scope) and not all(scope):
                raise ValueError("Incomplete scope")
            report = status(_approved(args) if all(scope) else None)
        else:
            report = _dispatch(args, _approved(args))
        code = 0 if report.get("state") in (None, "review", "passed") else 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            RecursionError, sqlite3.Error, subprocess.SubprocessError):
        report = dict(state="blocked", reason="invalid_scope_or_approval")
        code = 1
    print(json.dumps(report, ensure_ascii=False) if args.json else _arabic(report).strip())
    return code
