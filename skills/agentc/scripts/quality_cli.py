"""Coordinator-only GitHub status and offline candidate verification."""

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from policy import Policy
import quality
from quality_provider import LocalProvider, _git
from tracker import Blocked, GitHub, Tracker


def _private(path, project):
    path = Path(path).absolute()
    if (path.resolve(strict=True) != path or not path.is_dir()
            or path.is_relative_to(project.resolve(strict=True))
            or path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o077):
        raise PermissionError("Use a private coordinator directory outside the project")
    return path


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise PermissionError("Expected a coordinator file")
    return json.loads(path.read_text(encoding="utf-8"))


def status_scope(record):
    """Grant read access for one tracker binding only."""
    keys = ("repo", "project", "task", "issue", "branch", "pr")
    return "github-status", record["repo"], quality.digest({k: record.get(k) for k in keys})


def github_status(args):
    root = _private(args.state, args.project)
    api = GitHub(args.repo, args.project_id)
    flow = Tracker(root, api)
    tasks = [args.task] if args.task else sorted(p.stem for p in root.glob("*.json"))
    if args.live:
        if not args.task or not args.store or not args.actor:
            raise PermissionError("Specify the approved task, store and actor")
        policy = Policy(_private(args.store, args.project), args.project)
    rows = []
    for task in tasks:
        path = root / (task + ".json")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", task):
            raise ValueError("Invalid task")
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            raise Blocked("Missing task")
        record = flow._load(task)
        row = {k: record[k] for k in ("task", "issue", "item", "state", "pending", "branch",
                                     "base", "pr", "merged", "updated") if k in record}
        row["conflict"] = "conflict" in record
        if args.live:
            scope = status_scope(record)

            def authorize(repo, project, method, endpoint, data):
                return (method == "GET" and data is None
                        and (repo, project) == (args.repo, args.project_id)
                        and policy.request(args.actor, *scope)["allowed"] is True)

            api.authorize = authorize
            issue = flow._issue(record)
            row.update(state=issue["state"], updated=issue["updated_at"])
            if "branch" in record:
                ref = flow._find_branch(record["branch"])
                row["branch_tip"] = ref["object"]["sha"] if ref else None
            if "pr" in record:
                pr = api.request("GET", f"pulls/{record['pr']}")
                flow._binding(record, pr)
                row["pr_state"] = "merged" if pr["merged"] else pr["state"]
        rows.append(row)
    return dict(mode="live" if args.live else "cached", repo=args.repo, tasks=rows)


def file_scenario(files, requirement, data):
    """Contract data names a UTF-8 file, optionally a top-level JSON key."""
    if (not isinstance(data, dict) or set(data) not in ({"path"}, {"path", "key"})
            or not all(isinstance(value, str) for value in data.values())):
        raise ValueError("Unsupported scenario")
    try:
        text = files[data["path"]].decode("utf-8")
        if "key" not in data:
            return text
        return json.loads(text)[data["key"]]
    except KeyError as exc:
        raise quality.MissingObservation from exc


def verify_scope(task, plan):
    return "quality-verify", task, quality.digest(plan)


def verify(args):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", args.task):
        raise ValueError("Invalid task")
    policy = Policy(_private(args.store, args.project), args.project)
    path = policy.vault / ("quality-" + args.task + ".json")
    plan = _read(path)
    scope = verify_scope(args.task, plan)
    revision = plan["revision"]
    refs = plan["refs"]
    if set(refs) != {"base", "head", "candidate"} or not all(
            re.fullmatch(r"refs/[a-zA-Z0-9._/-]+", ref) for ref in refs.values()):
        raise ValueError("Expected explicit full refs")

    def authorized():
        return (_read(path) == plan
                and policy.request(args.actor, *scope)["allowed"] is True)

    if not authorized():
        raise PermissionError("Owner approval required")
    mirror = _private(plan["mirror"], args.project)

    def current():
        if not authorized():
            raise PermissionError("Verification approval changed")
        with policy._connect() as db:
            version, = db.execute("SELECT version FROM config").fetchone()
        pins = {k: _git(mirror, "show-ref", "--hash", "--verify", ref).decode().strip()
                for k, ref in refs.items()}
        return dict(pins, policy=version, acceptance=plan["revision"]["acceptance"])

    provider = LocalProvider(
        mirror, plan["evaluator"], current, plan["checks"], file_scenario,
        lambda rev, role, requirements: plan["reviews"].get(role),
        fixture_only=True, timeout=plan.get("timeout", 10),
        factory_aliases=plan.get("factory_aliases", False),
    )
    if "static_preview" in plan:
        from web_preview import StaticBrowser
        preview = plan["static_preview"]
        provider = StaticBrowser(provider, revision["candidate"],
                                 preview["index_sha256"], preview["version"])
    result = quality.verify(policy, revision, plan["attempt"], provider)
    # Local mirror refs and reviews cannot authorize a remote merge or publication.
    return dict(mode="local", status=result["status"], gates=result.get("gates", {}),
                failed=result.get("failed", {}), revision=result.get("revision"),
                blockers=result.get("blockers", []), advice=result.get("advice", []),
                exemptions=result.get("exemptions", {}),
                audit=result.get("audit"), screenshot_sha256=result.get("screenshot_sha256"),
                merge_allowed=False)


def main(argv):
    parser = argparse.ArgumentParser(prog="agentc " + " ".join(argv[:2]))
    status = argv[:2] == ["github", "status"]
    if not status and argv[:2] != ["quality", "verify"]:
        parser.error("أمر غير معروف")
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--store", type=Path, required=not status)
    parser.add_argument("--actor", required=not status)
    parser.add_argument("--task", required=not status)
    parser.add_argument("--json", action="store_true")
    if status:
        parser.add_argument("--state", required=True, type=Path)
        parser.add_argument("--repo", required=True)
        parser.add_argument("--project-id", required=True)
        parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv[2:])
    try:
        report = github_status(args) if status else verify(args)
        code = 0 if status or report["status"] == "passed" else 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError,
            sqlite3.Error, subprocess.SubprocessError):
        report = {"status": "blocked", "merge_allowed": False}
        code = 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    elif code == 2:
        print("تعذّر التحقق. راجع النطاق والصلاحيات والمخزن وبصمات النسخة.")
    elif status:
        print("حالة GitHub المباشرة" if args.live else "آخر حالة محفوظة محلياً")
        for row in report["tasks"]:
            print(f"{row['task']} · التذكرة {row.get('issue', '—')} ({row.get('state', '—')})"
                  f" · الفرع {row.get('branch', '—')} · طلب الدمج {row.get('pr', '—')}"
                  f" ({row.get('pr_state') or ('merged' if row.get('merged') else '—')})"
                  + (" · تعارض" if row["conflict"] else "")
                  + (" · تغيير معلّق" if row.get("pending") else ""))
    else:
        print({"stale": "تغيّرت النسخة", "repair": "يلزم الإصلاح", "escalate": "يلزم التصعيد",
               "passed": "نجحت الفحوص المحلية"}[report["status"]])
        for gate, result in report["gates"].items():
            print(gate, "نجاح" if result == "passed" else "فشل", *report["failed"][gate])
        for check, reason in report["exemptions"].items():
            print("غير منطبق", check, reason)
        for kind, label in (("blockers", "مانع"), ("advice", "اقتراح")):
            for item in report[kind]:
                print(label, item["role"], item["requirement"])
        print("هذا التقرير لا يمنح إذن الدمج.")
    return code
