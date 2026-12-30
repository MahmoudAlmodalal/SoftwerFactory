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
from subscription import COMMANDS, REJECTIONS, ambiguous_billing, command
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
    if "gateway_dir" in config["guard"]:
        paths.append(Path(config["guard"]["gateway_dir"]))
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
    scopes = {(a["worker"], a["cost"], a.get("model")) for task in broker.tasks.values()
              for a in task["attempts"][:3]}
    for name, tokens, model in sorted(scopes, key=lambda row: (row[0], row[1], row[2] or "")):
        reason = broker.preflight(name, tokens, model)
        hosts[name]["checks"].append(dict(ceiling=tokens, model=model, reason=reason))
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
        # Only the fixed rejection codes, never the host's own words.
        diagnosis = row["history"][-1].get("diagnosis", "") if row["history"] else ""
        if diagnosis.startswith("proposal ") and diagnosis[9:] in REJECTIONS:
            item["rejected"] = diagnosis[9:]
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


def agent_choice(value):
    name, _, model = value.partition(":")
    if name == "antigravity":
        name = "agy"
    if name not in COMMANDS:
        raise argparse.ArgumentTypeError("Choose agy, opencode, codex or claude")
    try:
        command(name, model or None)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use HOST:MODEL with a supported model") from exc
    return name, model or None


def select(args):
    plan = json.loads(args.manifest.read_text())
    tasks = runtime.validate(plan)
    task = tasks[args.task]
    attempts = task["attempts"]
    if (not 1 <= len(args.agent) <= min(3, len(attempts))
            or len(set(args.agent)) != len(args.agent)
            or attempts[0]["worker"] not in COMMANDS):
        raise ValueError("Expected distinct hosts within the existing attempt budget")
    selected = []
    for (host, model), old in zip(args.agent, attempts):
        attempt = dict(old, worker=host)
        attempt.pop("model", None)
        if model is not None:
            attempt["model"] = model
        selected.append(attempt)
    task["attempts"] = selected
    task["tool"] = selected[0]["worker"]
    task.pop("model", None)
    if "model" in selected[0]:
        task["model"] = selected[0]["model"]
    runtime.validate(plan)
    with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                   "w", encoding="utf-8") as out:
        json.dump(plan, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return dict(state="pending", task=args.task, reason="approval_required",
                attempts=[{k: a[k] for k in ("worker", "model", "cost", "review_cost") if k in a}
                          for a in selected])


def configure(project):
    """Use the existing discovery save path without granting execution rights."""
    choices = [
        ("Antigravity · Gemini Neon", "agy:gemini-4-neon-low"),
        ("Codex", "codex"),
        ("OpenCode · MiMo Free", "opencode:opencode/mimo-v2.6-flash-free"),
        ("OpenCode · DeepSeek Free", "opencode:opencode/deepseek-v4.1-flash-free"),
        ("Claude Code", "claude"),
    ]
    for i, (label, value) in enumerate(choices, 1):
        print(f"{i}. {label}   {value}")
    raw = input("اختر بالترتيب أرقاماً أو أسماء وكيل:موديل مفصولة بفواصل، أو اتركها فارغة للإلغاء\n")
    if not raw.strip():
        return 0
    args = []
    seen = set()
    for value in raw.replace("،", ",").split(","):
        value = value.strip()
        if value.isdecimal() and 1 <= int(value) <= len(choices):
            value = choices[int(value)-1][1]
        host, _ = agent_choice(value)
        if host in seen:
            raise ValueError("اختر نموذجاً واحداً لكل وكيل")
        seen.add(host)
        args.extend(["--agent", value])
    print("اختيار التخطيط فقط", ", ".join(args[1::2]))
    if input("لحفظ الاختيار اكتب نعم: ").strip() != "نعم":
        return 0
    import sys
    subprocess.run([sys.executable, "-B", Path(__file__).with_name("agentc.py"),
                    "--project", project, *args, "--save"], check=True, stdout=subprocess.DEVNULL)
    print("تم حفظ ترتيب الوكلاء دون تشغيل أي مهمة.")
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="agentc")
    commands = parser.add_subparsers(dest="action", required=True)
    hosts = commands.add_parser("hosts").add_subparsers(dest="report", required=True)
    wizard = hosts.add_parser("configure", help="اختيار الوكلاء والموديلات وترتيبهم")
    wizard.add_argument("--project", type=Path, default=Path.cwd())
    probe = hosts.add_parser("probe", help="Send a fixed synthetic request only")
    probe.add_argument("--agent", required=True, type=agent_choice, metavar="HOST:MODEL")
    probe.add_argument("--json", action="store_true")
    choose = hosts.add_parser("select", help="Write a new plan without approving or running it")
    choose.add_argument("--manifest", type=Path, required=True)
    choose.add_argument("--output", type=Path, required=True)
    choose.add_argument("--task", required=True)
    choose.add_argument("--agent", type=agent_choice, action="append", required=True,
                        help="HOST[:MODEL], repeat in priority order within existing attempts")
    choose.add_argument("--json", action="store_true")
    for name in ("status", "run", "resume"):
        cmd = hosts.add_parser(name) if name == "status" else commands.add_parser(name)
        for option in ("project", "manifest", "store", "actor"):
            cmd.add_argument("--" + option, required=name != "status",
                             type=str if option == "actor" else Path)
        cmd.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "hosts" and args.report == "configure":
        try:
            return configure(args.project)
        except (argparse.ArgumentTypeError, ValueError, EOFError, subprocess.SubprocessError):
            parser.error("لم يتم حفظ الاختيار. تحقّق من المشروع والوكيل والموديل.")
    try:
        if args.action == "hosts" and args.report == "probe":
            from host_probe import probe as check_host
            report = check_host(*args.agent)
        elif args.action == "hosts" and args.report == "select":
            report = select(args)
        elif args.action == "hosts":
            scope = [args.project, args.manifest, args.store, args.actor]
            if any(scope) and not all(scope):
                raise ValueError("Incomplete scope")
            report = status(_approved(args) if all(scope) else None)
        else:
            report = _dispatch(args, _approved(args))
        code = 0 if report.get("state") in (None, "review", "passed", "pending") else 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            RecursionError, sqlite3.Error, subprocess.SubprocessError):
        report = dict(state="blocked", reason="invalid_scope_or_approval")
        code = 1
    print(json.dumps(report, ensure_ascii=False) if args.json else _arabic(report).strip())
    return code
