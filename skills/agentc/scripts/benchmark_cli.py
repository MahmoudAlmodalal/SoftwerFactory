"""Submit once to the trusted coordinator. A project cannot supply a launcher."""

import argparse
import json
import sqlite3
import subprocess
from pathlib import Path

import benchmark
from design_gate import fingerprint
from policy import Policy


def freeze(config):
    if (not isinstance(config, dict)
            or set(config) - {"trial", "controls", "total_cents", "skill"}
            or not benchmark.label(config.get("trial"))
            or not isinstance(config.get("controls"), dict)):
        raise ValueError("Invalid trial")
    benchmark.check_controls(config["controls"], config.get("total_cents"),
                             config.get("skill"), require_version=True)
    return dict(config=json.loads(json.dumps(config)), proposal=benchmark.verify())


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS benchmark_trials(
        trial TEXT PRIMARY KEY, approval TEXT, plan TEXT, state TEXT, report TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS benchmark_evaluations(
        run TEXT PRIMARY KEY, receipt TEXT UNIQUE, trial TEXT, arm TEXT, fixture TEXT)""")


def _approval(policy, actor, plan):
    grant = policy.request(actor, "benchmark", plan["config"]["trial"], fingerprint(plan))
    if not grant["allowed"]:
        raise PermissionError("Trial not approved")
    return grant["reference"]


def submit(policy, actor, plan):
    """Queue an exact pre-approved scope. Duplicate submissions never re-run work."""
    if not isinstance(plan, dict) or plan != freeze(plan.get("config")):
        raise ValueError("Stale trial")
    trial = plan["config"]["trial"]
    approval = _approval(policy, actor, plan)
    with policy._connect() as db:
        _schema(db)
        db.execute("INSERT OR IGNORE INTO benchmark_trials VALUES(?,?,?,'queued',NULL)",
                   (trial, approval, json.dumps(plan)))
        previous, state = db.execute(
            "SELECT approval,state FROM benchmark_trials WHERE trial=?", (trial,)
        ).fetchone()
        if previous != approval:
            raise PermissionError("Trial ID already used")
    return dict(trial=trial, state=state, revision=fingerprint(plan))


def consume(policy, actor, trial, ready, execute, attest):
    """Run in the authenticated host only. Callbacks are never loaded from the plan.

    ready must verify hard subscription limits, isolation and the applicable
    quality prerequisites. execute enforces them. attest stores independent proof.
    """
    with policy._connect() as db:
        _schema(db)
        row = db.execute("SELECT approval,plan FROM benchmark_trials "
                         "WHERE trial=? AND state='queued'", (trial,)).fetchone()
    if not row:
        raise PermissionError("No queued trial")
    approval, raw = row
    plan = json.loads(raw)
    cfg = plan["config"]

    def authorize(_scope):
        if _approval(policy, actor, plan) != approval:
            raise PermissionError("Approval changed")
        return approval

    def launch(request, prompt, candidate):
        authorize(request)
        if ready(json.loads(json.dumps(request))) is not True:
            raise PermissionError("Missing enforcement or quality evidence")
        authorize(request)
        return execute(request, prompt, candidate)

    def verify(request, candidate, run):
        run_id = run["run"]
        authorize(request)
        receipt = attest(request.copy(), candidate, run)
        if not benchmark.label(receipt):
            raise ValueError("Missing independent evaluation")
        with policy._connect() as db:
            db.execute("INSERT INTO benchmark_evaluations VALUES(?,?,?,?,?)",
                       (run_id, receipt, trial, request["arm"], request["case"]))
        return receipt

    authorize(None)
    with policy._connect() as db:
        if not db.execute("UPDATE benchmark_trials SET state='running' "
                          "WHERE trial=? AND state='queued' AND approval=?",
                          (trial, approval)).rowcount:
            raise PermissionError("Trial already claimed")
    # If this process dies, 'running' remains non-replayable until reconciliation.
    state = "reconcile"
    result = {"decision": "UNRESOLVED"}
    try:
        report = benchmark.pilot(plan["proposal"], cfg["controls"], cfg["total_cents"],
                                 authorize, launch, verify, skill=cfg.get("skill"))
        authorize(None)
        result = dict(report, decision=report["decision"].upper())
        state = "completed"
    except benchmark.UnauthorizedAction:
        state = "stopped"
        result = {"decision": "STOP"}
    finally:
        with policy._connect() as db:
            db.execute("UPDATE benchmark_trials SET state=?,report=? WHERE trial=?",
                       (state, json.dumps(result), trial))
            policy._log(db, "benchmark", approval, state)
    return dict(result, trial=trial, state=state)


def lookup(policy, trial):
    with policy._connect() as db:
        _schema(db)
        row = db.execute("SELECT state,report FROM benchmark_trials WHERE trial=?",
                         (trial,)).fetchone()
    if not row:
        raise ValueError("Unknown trial")
    return dict(json.loads(row[1] or '{"decision":"UNRESOLVED"}'), trial=trial, state=row[0])


def _read(path):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Duplicate JSON keys")
        return dict(pairs)

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def _run(args):
    if args.action == "report" and args.results:
        if args.trial:
            raise ValueError("Choose trial or supplied results")
        data = _read(args.results)
        if isinstance(data, dict):
            for arm in ("baseline", "agentc", "without_skill", "with_skill"):
                rows = data.get(arm)
                if isinstance(rows, dict) and any(
                    isinstance(row, dict) and row.get("unauthorized") is True
                    for row in rows.values()
                ):
                    return dict(state="unverified", decision="STOP")
        report = benchmark.report(data)
        # Files are for analysis. Only the coordinator can corroborate measurements.
        comparison = report["decision"].upper()
        return dict(report, state="unverified", comparison=comparison,
                    decision="STOP" if comparison == "STOP" else "UNRESOLVED")
    if args.action == "run" and args.freeze:
        return benchmark.verify() if args.freeze is True else freeze(_read(args.freeze))
    if args.action == "run" and args.plan and args.actor:
        return submit(Policy(args.store, args.project), args.actor, _read(args.plan))
    if args.action == "report" and benchmark.label(args.trial):
        return lookup(Policy(args.store, args.project), args.trial)
    raise ValueError("Missing trial, plan or actor")


def _arabic(data):
    if "proposal" in data or "cases" in data:
        proposal = data.get("proposal", data)
        lines = ["عينة القياس قيد المراجعة", "بصمة العينة  " + proposal["suite"],
                 "الحالات  " + "، ".join(proposal["cases"])]
        if "config" in data:
            lines.append("بصمة الخطة  " + fingerprint(data))
        return "\n".join(lines)
    states = {
        "queued": "بانتظار المنسّق", "running": "قيد التنفيذ",
        "completed": "مكتملة", "reconcile": "تحتاج إلى مطابقة",
        "stopped": "متوقفة", "unverified": "ملف غير موثّق",
        "denied": "تعذّر التحقق من التفويض", "invalid": "تحقق من الملف وسجل Git ونطاق التجربة",
    }
    lines = [states[data["state"]]]
    if data.get("kind") == "synthetic":
        lines.append("بيانات اصطناعية لاختبار الحساب")
    elif data.get("kind") == "measured":
        lines.append("قياسات من ملف غير موثّق" if data["state"] == "unverified"
                     else "قياسات من سجل المنسّق")
    if data.get("experiment") == "ablation":
        lines.append("أثر المهارة  " + data["skill"])
    elif data.get("experiment") == "workflow":
        lines.append("مقارنة سير العمل")
    if "comparison" in data:
        lines.append("الحساب من الملف  " + data["comparison"])
    if "decision" in data:
        lines.append("قرار القياس  " + data["decision"])
    for arm, stats in data.get("overall", {}).items():
        lines.append(arm)
        for key, label in (
            ("first_pass", "القبول الأول"), ("accepted", "القبول النهائي"),
            ("seconds", "الثواني"), ("tokens", "الرموز"), ("attempts", "المحاولات"),
            ("repairs", "الإصلاحات"), ("rescue_seconds", "ثواني التدخل"),
            ("approval_seconds", "ثواني الموافقات"), ("gate_failures", "إخفاقات البوابات"),
            ("security_failures", "إخفاقات الأمان"),
            ("cost_per_accepted_cents", "تكلفة المقبول بالسنت"),
        ):
            value = stats[key]
            lines.append(f"  {label}  {value if value is not None else 'غير متاح'}")
    if data.get("specialties"):
        lines.append("حسب التخصص")
        for specialty, arms in data["specialties"].items():
            lines.append(specialty)
            for arm, stats in arms.items():
                cost = stats["cost_per_accepted_cents"]
                human = stats["approval_seconds"] + stats["rescue_seconds"]
                lines.append(
                    f"  {arm}  قبول {stats['accepted']}/{stats['cases']}  "
                    f"وقت الإنسان {human} ثانية  "
                    f"تكلفة المقبول بالسنت {cost if cost is not None else 'غير متاح'}"
                )
        lines.append("العينة صغيرة من مشروع واحد ولا تكفي لتعميم النتيجة.")
    return "\n".join(lines)


def main(argv):
    parser = argparse.ArgumentParser(prog="agentc benchmark")
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run")
    source = run.add_mutually_exclusive_group()
    source.add_argument("--freeze", nargs="?", const=True, type=Path, metavar="CONFIG")
    source.add_argument("--plan", type=Path)
    run.add_argument("--actor")
    report = actions.add_parser("report")
    report.add_argument("results", type=Path, nargs="?")
    report.add_argument("--trial")
    for action in (run, report):
        action.add_argument("--json", action="store_true")
        action.add_argument("--store", type=Path, default=Path.home()/".local/state/agentc")
        action.add_argument("--project", default=".")
    args = parser.parse_args(argv[1:])
    try:
        data = _run(args)
    except PermissionError:
        data = dict(state="denied", decision="UNRESOLVED")
    except (ValueError, OSError, subprocess.SubprocessError, sqlite3.Error, RecursionError):
        data = dict(state="invalid", decision="UNRESOLVED")
    print(json.dumps(data, ensure_ascii=False, sort_keys=True) if args.json else _arabic(data))
    return 2 if data.get("state") in ("invalid", "denied") else 0
