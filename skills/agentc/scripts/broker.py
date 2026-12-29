"""Project-local subscription ledger. Only an authenticated coordinator calls this API."""

import argparse
import json
import re
import secrets
import shutil
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

import quality
from design_gate import DecisionStore, fingerprint
from policy import Policy, _reference
from subscription import COMMANDS, billing
from subscription_runner import Lease, SubscriptionRunner, _verify


@dataclass(frozen=True)
class Proof:
    """Fresh evidence from the operator's enforcement boundary, never the project."""
    account: str
    auth: str
    confirmed: bool
    available: bool
    bounded: bool
    isolated: bool


def _target(host):
    return fingerprint({k: str(v) for k, v in asdict(host).items()})


def _binding(request):
    return fingerprint([request.revision, request.task, request.attempt, request.host,
                        _target(request.target), request.tokens, request.prompt_sha256])


def _migrate(policy):
    # Use the same transaction and lock as policy revocation.
    with policy._connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS broker_schema(version INTEGER)")
        version = db.execute("SELECT version FROM broker_schema").fetchone()
        if version == (2,):
            return
        if version == (1,):
            db.execute("ALTER TABLE leases ADD COLUMN reviewed_patch TEXT")
            db.execute("UPDATE broker_schema SET version=2")
            return
        if version:
            raise ValueError("Unsupported broker schema")
        db.execute("""CREATE TABLE broker_plan(
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision TEXT,
            binding TEXT, ceiling INTEGER, plan_id TEXT)""")
        db.execute("""CREATE TABLE leases(
            id TEXT PRIMARY KEY, revision TEXT, task TEXT, attempt INTEGER,
            host TEXT, binding TEXT, cap INTEGER, review INTEGER, expires INTEGER,
            state TEXT, spent INTEGER DEFAULT 0, held INTEGER, outcome TEXT, reviewed_patch TEXT,
            UNIQUE(revision,task,attempt))""")
        db.execute("""CREATE TABLE broker_events(
            id TEXT, event TEXT, at INTEGER, spent INTEGER, held INTEGER)""")
        db.execute("CREATE TABLE broker_hosts(host TEXT PRIMARY KEY, reason TEXT, at INTEGER)")
        db.execute("INSERT INTO broker_schema VALUES(2)")


def _event(db, key, event):
    db.execute("""INSERT INTO broker_events SELECT id,?,?,spent,held
                  FROM leases WHERE id=?""", (event, int(time.time()), key))


def _transition(db, key, state, spent, held, outcome):
    db.execute("UPDATE leases SET state=?, spent=?, held=?, outcome=? WHERE id=?",
               (state, spent, held, outcome, key))
    _event(db, key, outcome)


@contextmanager
def _ledger(policy):
    with policy._connect() as db:
        db.row_factory = sqlite3.Row
        expired = db.execute("SELECT id FROM leases WHERE state='reserved' AND expires<=?",
                             (int(time.time()),)).fetchall()
        for row in expired:
            _transition(db, row["id"], "released", 0, 0, "expired")
        yield db


def snapshot(policy):
    with _ledger(policy) as db:
        plan = db.execute("SELECT revision,ceiling,plan_id FROM broker_plan").fetchone()
        leases = [dict(r) for r in db.execute(
            """SELECT id,revision,task,attempt,host,state,spent,held,outcome,expires
               FROM leases ORDER BY rowid""")]
        hosts = {r["host"]: dict(r) for r in db.execute("SELECT * FROM broker_hosts")}
        history = [dict(r) for r in db.execute("SELECT * FROM broker_events ORDER BY rowid")]
    spent = sum(r["spent"] for r in leases)
    held = sum(r["held"] for r in leases)
    ceiling = plan["ceiling"] if plan else 0
    return dict(plan=dict(plan) if plan else None, accounts=hosts,
                budget=dict(ceiling=ceiling, spent=spent, held=held,
                            available=max(0, ceiling - spent - held)),
                reservations=leases, history=history)


class LocalBroker:
    """One active approved plan per project. Accounting survives plan changes."""

    def __init__(self, policy, actor, plan, revision, hosts, guard=None):
        from runtime import validate

        self.policy = policy
        self.actor = actor
        self.plan = json.loads(json.dumps(plan))
        self.tasks = validate(self.plan)
        if not re.fullmatch("[0-9a-f]{64}", revision) or any(
            a["worker"] not in COMMANDS for t in self.tasks.values() for a in t["attempts"]
        ):
            raise ValueError("Expected a subscription plan and revision")
        self.revision = revision
        self.hosts = dict(hosts)
        self.guard = guard
        _migrate(policy)

    @property
    def binding(self):
        pins = [self.revision, self.plan, {k: _target(v) for k, v in self.hosts.items()}]
        guard_pin = getattr(self.guard, "binding", None)
        if guard_pin is not None:
            pins.append(guard_pin)
        return fingerprint(pins)

    def runner(self):
        return SubscriptionRunner(self.revision, self.hosts, self)

    def approve(self):
        """One owner action covering a reviewed plan and its exact host pins."""
        design = DecisionStore(self.policy)
        for key, task in self.tasks.items():
            if (not quality.covers_task(self.policy, task)
                    or design.check(self.actor, key, task)["pending"]):
                raise PermissionError("Missing design approval or sealed acceptance")
        binding = self.binding
        with _ledger(self.policy) as db:
            cfg = db.execute("SELECT owner,version FROM config").fetchone()
            if not cfg or cfg["owner"] != self.actor:
                raise PermissionError("Only the project owner may approve")
            active = db.execute("SELECT binding FROM broker_plan").fetchone()
            if active and active[0] != binding and db.execute(
                "SELECT 1 FROM leases WHERE state IN ('reserved','running','unknown','review')"
            ).fetchone():
                raise PermissionError("Reconcile outstanding work first")
            grants = [("task", k, fingerprint(t)) for k, t in self.tasks.items()]
            grants += [("run", self.plan["id"], self.revision),
                       ("broker", self.plan["id"], binding)]
            for grant in grants:
                scope = _reference(self.actor, *grant, *cfg)
                db.execute("INSERT OR IGNORE INTO grants VALUES(?)", (scope,))
                self.policy._log(db, "approve", scope, "approved")
            db.execute("INSERT OR REPLACE INTO broker_plan VALUES(1,?,?,?,?)",
                       (self.revision, binding, self.plan["budget"], self.plan["id"]))

    def _authorized(self, db, task):
        active = db.execute("SELECT binding FROM broker_plan").fetchone()
        cfg = db.execute("SELECT owner,version FROM config").fetchone()
        if not active or active[0] != self.binding or not cfg or cfg[0] != self.actor:
            return False
        grants = [("broker", self.plan["id"], active[0]),
                  ("run", self.plan["id"], self.revision),
                  ("task", task["id"], fingerprint(task))]
        design = DecisionStore(self.policy)
        for view, version in task["views"].items():
            record = design.findings(view, version)
            if not record:
                return False
            grants.append(("architecture", view, fingerprint(record)))
        return quality.covers_task(self.policy, task) and all(
            db.execute("SELECT 1 FROM grants WHERE scope=?",
                       (_reference(self.actor, *grant, *cfg),)).fetchone()
            for grant in grants)

    def authorized(self):
        """Confirm all pins and approvals before the CLI calls the guard."""
        with _ledger(self.policy) as db:
            return all(self._authorized(db, task) for task in self.tasks.values())

    def preflight(self, host, tokens, model=None):
        target = self.hosts.get(host)
        reason = "missing_host"
        if target and host in COMMANDS:
            try:
                _verify(target)
                reason = "missing_enforcement"
                if self.guard is not None:
                    options = {} if model is None else {"model": model}
                    proof = self.guard.inspect(host, target, tokens, **options)
                    if (not isinstance(proof, Proof) or proof.account != target.account
                            or proof.auth != billing(host) or proof.confirmed is not True):
                        reason = "unverified_account"
                    elif proof.isolated is not True:
                        reason = "missing_isolation"
                    elif proof.bounded is not True:
                        reason = "missing_cap"
                    elif proof.available is False:
                        reason = "exhausted"
                    elif proof.available is True:
                        reason = "ready"
            except (ValueError, OSError, TypeError):
                reason = "verification_failed"
        if host in COMMANDS:
            with _ledger(self.policy) as db:
                db.execute("INSERT OR REPLACE INTO broker_hosts VALUES(?,?,?)",
                           (host, reason, int(time.time())))
        return reason

    def _attempt(self, request):
        task = self.tasks.get(request.task)
        n = request.attempt
        if (request.revision != self.revision or not task or type(n) is not int
                or not 1 <= n <= min(3, len(task["attempts"]))
                or type(request.tokens) is not int
                or request.target != self.hosts.get(request.host)
                or not re.fullmatch("[0-9a-f]{64}", request.prompt_sha256)):
            raise PermissionError("Unapproved request")
        attempt = task["attempts"][n - 1]
        if (request.host != attempt["worker"] or request.tokens != attempt["cost"]
                or request.model != attempt.get("model")):
            raise PermissionError("Wrong host or cap")
        return task, attempt.get("review_cost", 0)

    def reserve(self, request):
        task, review = self._attempt(request)
        reason = self.preflight(request.host, request.tokens, request.model)
        if reason != "ready":
            raise PermissionError(reason)
        key = secrets.token_hex(16)
        cap = request.tokens + review
        with _ledger(self.policy) as db:
            if not self._authorized(db, task):
                raise PermissionError("Approval required")
            if db.execute("""SELECT 1 FROM leases WHERE state='unknown' OR
                    (task=? AND state IN ('reserved','running','review'))""",
                          (request.task,)).fetchone():
                raise PermissionError("Reconciliation required")
            count = db.execute("""SELECT count(*) FROM leases
                WHERE task=? AND state!='released'""", (request.task,)).fetchone()[0]
            if count >= 3:
                raise PermissionError("Task attempt limit reached")
            used, task_used = db.execute("""SELECT coalesce(sum(spent+held),0),
                coalesce(sum(CASE WHEN task=? THEN spent+held ELSE 0 END),0) FROM leases""",
                                         (request.task,)).fetchone()
            if used + cap > self.plan["budget"] or task_used + cap > task["budget"]:
                raise PermissionError("Budget exhausted")
            try:
                db.execute("""INSERT INTO leases
                    (id,revision,task,attempt,host,binding,cap,review,expires,state,held,outcome)
                    VALUES(?,?,?,?,?,?,?,?,?,'reserved',?,'reserved')""",
                           (key, request.revision, request.task, request.attempt,
                            request.host, _binding(request), request.tokens, review,
                            int(time.time()) + 300, cap))
            except sqlite3.IntegrityError as exc:
                raise PermissionError("Attempt already recorded") from exc
            _event(db, key, "reserved")
        return Lease(request, key, billing(request.host), approved=True, confirmed=True,
                     available=True, bounded=True, isolated=True)

    def consume(self, lease):
        request = lease.request
        task, _ = self._attempt(request)
        if self.preflight(request.host, request.tokens, request.model) != "ready":
            return False
        with _ledger(self.policy) as db:
            row = db.execute("SELECT * FROM leases WHERE id=? AND state='reserved'",
                             (lease.identifier,)).fetchone()
            if (not row or row["binding"] != _binding(request)
                    or not self._authorized(db, task)
                    or db.execute("SELECT 1 FROM leases WHERE state='unknown'").fetchone()):
                return False
            # Trusted local guard binds the process boundary to this exact, single-use grant.
            if (self.guard.permit(lease) is not True
                    or row["expires"] <= time.time()):
                return False
            _transition(db, row["id"], "running", 0, row["held"], "started")
            return True

    def release(self, key):
        with _ledger(self.policy) as db:
            if not db.execute("SELECT 1 FROM leases WHERE id=? AND state='reserved'",
                              (key,)).fetchone():
                return False
            _transition(db, key, "released", 0, 0, "released")
            return True

    def settle(self, key, status, tokens):
        with _ledger(self.policy) as db:
            row = db.execute("SELECT * FROM leases WHERE id=? AND state='running'",
                             (key,)).fetchone()
            if not row:
                return False
            if (status not in ("review", "blocked") or type(tokens) is not int
                    or not 0 < tokens <= row["cap"]):
                _transition(db, key, "unknown", 0, row["held"], "unknown")
            elif status == "review":
                _transition(db, key, "review", tokens, row["review"], "review")
            else:
                _transition(db, key, "settled", tokens, 0, "blocked")
            return True

    def abandon_review(self, key):
        """No review can be performed when a candidate was lost or rejected locally."""
        with _ledger(self.policy) as db:
            row = db.execute("SELECT * FROM leases WHERE id=? AND state='review'",
                             (key,)).fetchone()
            if row:
                _transition(db, key, "settled", row["spent"], 0, "candidate_lost")

    def reviewed(self, key, verdict, tokens=None, *, patch_sha256=None):
        if verdict not in ("passed", "repair"):
            raise ValueError("Missing review decision")
        pin = None
        if patch_sha256 is not None:
            if not re.fullmatch("[0-9a-f]{64}", patch_sha256):
                raise ValueError("Invalid review digest")
            pin = fingerprint([self.binding, patch_sha256])
        with _ledger(self.policy) as db:
            row = db.execute("SELECT * FROM leases WHERE id=?", (key,)).fetchone()
            if (not row or row["revision"] != self.revision
                    or not self._authorized(db, self.tasks[row["task"]])):
                return False
            if row["state"] != "review":
                return (row["state"] == "settled" and row["outcome"] == verdict
                        and row["reviewed_patch"] == pin)
            cost = row["review"] if tokens is None else tokens
            if type(cost) is not int or not 0 <= cost <= row["review"]:
                raise ValueError("Invalid review cost")
            db.execute("UPDATE leases SET reviewed_patch=? WHERE id=?", (pin, key))
            _transition(db, key, "settled", row["spent"] + cost, 0, verdict)
            return True

    def review_verdict(self, task, patch_sha256):
        """Replay only a previously settled verdict for the latest exact patch."""
        with _ledger(self.policy) as db:
            row = db.execute("""SELECT state,outcome,reviewed_patch FROM leases
                WHERE revision=? AND task=? ORDER BY attempt DESC LIMIT 1""",
                             (self.revision, task)).fetchone()
            if (row and row["state"] == "settled" and row["outcome"] in ("passed", "repair")
                    and row["reviewed_patch"] == fingerprint([self.binding, patch_sha256])
                    and self._authorized(db, self.tasks[task])):
                return row["outcome"]

    def approved_review(self, task, attempt, key, patch_sha256):
        """Return the current policy version for an exact, independently accepted patch."""
        with _ledger(self.policy) as db:
            receipt = db.execute("""SELECT 1 FROM leases WHERE id=? AND revision=?
                AND task=? AND attempt=? AND state='settled' AND outcome='passed'
                AND reviewed_patch=?""", (key, self.revision, task, attempt,
                                          fingerprint([self.binding, patch_sha256]))).fetchone()
            if not receipt or not self._authorized(db, self.tasks[task]):
                raise PermissionError("Missing current review and authorization")
            return db.execute("SELECT version FROM config").fetchone()[0]

    def reconcile(self, key, lookup):
        """Only trusted final evidence can resolve a lost invocation without replay."""
        proof = lookup(key)
        if (not isinstance(proof, dict) or proof.get("id") != key
                or proof.get("final") is not True or type(proof.get("tokens")) is not int
                or proof["tokens"] < 0):
            return False
        with _ledger(self.policy) as db:
            row = db.execute("SELECT * FROM leases WHERE id=?", (key,)).fetchone()
            if not row or row["state"] not in ("running", "unknown"):
                return False
            _transition(db, key, "settled", proof["tokens"], 0, "reconciled")
            return True

    def status(self):
        return snapshot(self.policy)


_LABELS = {
    "model": "النموذج", "mode": "النمط", "probe": "تجربة اتصال ببيانات وهمية",
    "attempts": "المحاولات", "cost": "سقف التنفيذ", "review_cost": "سقف المراجعة",
    "worker": "الوكيل", "tokens": "الرموز", "host_failed": "تعذر تشغيل الوكيل",
    "patch": "التعديل التجريبي",
    "unexpected_response": "لم يمكن التحقق من النتيجة", "timeout": "انتهت المهلة",
    "ambiguous_billing": "احتمال فوترة خارج الاشتراك",
    "hosts": "المضيفون", "checks": "الفحوص", "used": "المستخدم والمحجوز",
    "sha256": "بصمة التعديل", "approval_required": "الموافقة مطلوبة",
    "invalid_scope_or_approval": "تحقّق من النطاق وإعدادات المنسّق والموافقات",
    "missing sealed acceptance": "يلزم اعتماد اختبارات القبول",
    "missing task inputs": "بيانات المهمة ناقصة", "revision changed": "تغيّرت النسخة",
    "attempt limit": "استنفدت المحاولات",
    "ceiling": "السقف", "spent": "المحتسب", "held": "المحجوز", "available": "المتاح",
    "accounts": "آخر فحص للحسابات", "reservations": "الحجوزات", "budget": "الميزانية",
    "candidate_lost": "تعذّرت مراجعة التعديل", "history": "السجل", "plan": "الخطة", "plan_id": "معرّف الخطة", "revision": "الإصدار",
    "state": "الحالة", "task": "المهمة", "attempt": "المحاولة", "host": "الأداة",
    "outcome": "النتيجة", "event": "الحدث", "expires": "انتهاء الحجز الأولي",
    "reason": "الفحص", "id": "المعرّف", "at": "التوقيت", "ready": "جاهز عند الفحص",
    "missing_host": "الأداة غير مهيأة", "missing_enforcement": "ضمانات التنفيذ غير متوفرة",
    "unverified_account": "الحساب غير موثق", "missing_isolation": "العزل غير مضمون",
    "missing_cap": "سقف الاستهلاك غير مضمون", "exhausted": "نفدت الحصة",
    "verification_failed": "تعذر التحقق", "reserved": "محجوز", "running": "قيد التنفيذ",
    "settled": "تمت التسوية", "released": "محرر", "review": "بانتظار المراجعة",
    "unknown": "بانتظار المطابقة", "reconciled": "تمت المطابقة", "expired": "منتهي",
    "blocked": "متوقف", "started": "بدأ التشغيل", "passed": "مقبول", "repair": "إصلاح",
    "installed": "مثبت محلياً", "last_check": "آخر فحص", "unchecked": "لم يتم الفحص",
    "tasks": "المهام", "pending": "معلقة", "failed": "فشلت", "paused": "متوقفة مؤقتاً",
    "cancelled": "ملغاة", "escalated": "تحتاج تدخلاً", "infrastructure": "خلل في البيئة",
}


def _arabic(value, indent=""):
    if isinstance(value, (dict, list)):
        if not value:
            return "—"
        items = value.items() if isinstance(value, dict) else enumerate(value, 1)
        return "\n" + "\n".join(
            f"{indent}{_LABELS.get(k,k)}  {_arabic(v, indent+'  ')}" for k, v in items)
    if isinstance(value, bool):
        return "نعم" if value else "لا"
    return _LABELS.get(value, str(value)) if value is not None else "—"


def cli(argv):
    parser = argparse.ArgumentParser(prog="agentc broker")
    parser.add_argument("report", choices=("status", "accounts", "budget", "reservations",
                                          "history", "doctor"))
    parser.add_argument("--project", default=".")
    parser.add_argument("--store", type=Path, default=Path.home()/".local/state/agentc")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    policy = Policy(args.store, args.project)
    _migrate(policy)
    data = snapshot(policy)
    if args.report == "doctor":
        report = {host: dict(installed=bool(shutil.which(host)),
                             last_check=data["accounts"].get(host, {}).get("reason", "unchecked"))
                  for host in COMMANDS}
    elif args.report == "status":
        counts = {}
        if data["plan"]:
            path = policy.vault / ("runtime-" + data["plan"]["plan_id"]) / "state.json"
            if path.is_file():
                state = json.loads(path.read_text())
                if state["revision"] == data["plan"]["revision"]:
                    for row in state["tasks"].values():
                        key = row["status"]
                        counts[key] = counts.get(key, 0) + 1
        report = dict(plan=data["plan"], budget=data["budget"], tasks=counts,
                      accounts=data["accounts"])
    else:
        report = data[args.report]
    print(json.dumps(report, ensure_ascii=False) if args.json else
          _arabic({args.report: report} if args.report not in ("status","doctor") else report).strip())
