"""Policy-scoped observations, private incident records and redacted tracker sync."""

import hashlib
import re
import time
from collections import Counter
from contextlib import closing, contextmanager
import json
import sqlite3
import uuid

DEFECTS = {"regression", "configuration", "dependency"}
CHECKS = {"code", "tests", "security", "acceptance", "product", "monitoring"}


def _positive(n):
    return type(n) is int and n > 0


class Monitor:
    """live() is a trusted reader of this project's healthy deployment receipt."""

    def __init__(self, policy, actor, live, signals, retention, clock=time.time):
        signals = frozenset(signals)
        if (
            not signals
            or not signals <= {"availability", "latency"}
            or not _positive(retention)
        ):
            raise ValueError("Invalid monitoring scope")
        self.policy, self.actor, self.live = policy, actor, live
        self.clock, self.retention, self.signals = clock, retention, signals
        self.path = policy.vault / "incidents.db"
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS incidents(
                id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT, expires REAL, body TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS observations(
                scope TEXT, event TEXT, expires REAL, evidence TEXT, ticket INTEGER,
                PRIMARY KEY(scope, event))""")

    @property
    def scope(self):
        return "monitor", ",".join(sorted(self.signals)), str(self.retention)

    def _authorize(self):
        if not self.policy.request(self.actor, *self.scope)["allowed"]:
            raise PermissionError("Monitoring disabled")

    @contextmanager
    def _transaction(self):
        now = self.clock()
        scope = json.dumps([self.actor, *self.scope])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM incidents WHERE expires <= ?", (now,))
            db.execute("DELETE FROM observations WHERE expires <= ?", (now,))
            self._authorize()
            tickets = {
                key: json.loads(body)
                for key, body in db.execute(
                    "SELECT id,body FROM incidents WHERE scope=? ORDER BY id", (scope,)
                )
            }

            def insert():
                expires = now + self.retention
                number = db.execute(
                    "INSERT INTO incidents(scope,expires) VALUES(?,?)", (scope, expires)
                ).lastrowid
                ticket = {"id": number, "expires": expires, "task": "I" + uuid.uuid4().hex}
                tickets[number] = ticket
                return ticket

            yield tickets, insert, db, scope, now
            db.executemany(
                "UPDATE incidents SET body=? WHERE id=?",
                [(json.dumps(ticket), key) for key, ticket in tickets.items()],
            )

    def purge(self):
        """Schedule even after collection is revoked."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            now = self.clock()
            db.execute("DELETE FROM incidents WHERE expires <= ?", (now,))
            db.execute("DELETE FROM observations WHERE expires <= ?", (now,))

    def tickets(self):
        with self._transaction() as (tickets, *_):
            return list(tickets.values())

    def probe(self, signal, measure, *, event_id=None):
        """Run only a trusted boolean check and confirm the deployment still matches."""
        self._authorize()
        if signal not in self.signals:
            raise PermissionError("Signal outside approved scope")
        release = self.live()
        if not isinstance(release, str) or not re.fullmatch("[0-9a-f]{64}", release):
            raise ValueError("No active deployment")
        result = measure(release)
        if type(result) is not bool:
            raise ValueError("Expected a boolean observation")
        return self.observe(signal, release, "healthy" if result else "failed", None,
                            event_id=event_id)

    def observe(self, signal, release, status, details, *, event_id=None):
        # Keep raw event ids and free-form details outside the incident store.
        with self._transaction() as (tickets, insert, db, scope, now):
            if (
                signal not in self.signals
                or status not in ("failed", "healthy")
                or not isinstance(release, str)
                or not re.fullmatch("[0-9a-f]{64}", release)
                or release != self.live()
            ):
                raise ValueError("Unexpected observation")
            self._authorize()
            if event_id is not None:
                if (not isinstance(event_id, str) or not event_id.strip()
                        or len(event_id) > 256):
                    raise ValueError("Invalid observation ID")
                key = hashlib.sha256(json.dumps([self.policy.vault.name, scope, event_id]).encode()).hexdigest()
                evidence = json.dumps([signal, release, status])
                row = db.execute("SELECT evidence,ticket FROM observations WHERE scope=? AND event=?",
                                 (scope, key)).fetchone()
                if row:
                    if row[0] != evidence:
                        raise ValueError("Conflicting observation replay")
                    return row[1]
            number = self._record(tickets, insert, signal, release, status)
            if event_id is not None:
                expires = tickets[number]["expires"] if number else now + self.retention
                db.execute("INSERT INTO observations VALUES(?,?,?,?,?)",
                           (scope, key, expires, evidence, number))
            return number

    @staticmethod
    def _record(tickets, insert, signal, release, status):
        for ticket in tickets.values():
            if (ticket["signal"] == signal and ticket["state"] == "verifying"
                    and ticket["fix"] == release):
                ticket.update(state="closed" if status == "healthy" else "open", observed=status)
                if status == "failed":
                    ticket["count"] += 1
                return ticket["id"]
        if status == "healthy":
            return None
        for ticket in tickets.values():
            if (ticket["signal"] == signal and ticket["state"] == "open"
                    and release in (ticket["release"], ticket.get("fix"))):
                ticket["count"] += 1
                return ticket["id"]
        ticket = insert()
        ticket.update(release=release, signal=signal, count=1, state="open")
        return ticket["id"]

    def tracker_scope(self, tracker):
        repo, project = tracker.api.repo, tracker.api.project
        if not all(isinstance(value, str) and value.strip() for value in (repo, project)):
            raise ValueError("Missing maintenance destination")
        pin = hashlib.sha256(json.dumps([repo, project, *self.scope]).encode()).hexdigest()
        return "incident-sync", repo, pin

    def sync(self, number, tracker):
        """Pin a real tracker before I/O so an interrupted call cannot retarget a ticket."""
        from tracker import Tracker

        concrete = isinstance(tracker, Tracker)
        if concrete:
            grant = self.tracker_scope(tracker)
            with self._transaction() as (tickets, *_):
                if not self.policy.request(self.actor, *grant)["allowed"]:
                    raise PermissionError("Incident export not approved")
                ticket = tickets[number]
                if ticket.get("destination", grant[2]) != grant[2]:
                    raise PermissionError("Incident destination changed")
                if ticket.get("fix") and not ticket.get("verified"):
                    raise PermissionError("Cannot export an unverified local repair")
                ticket["destination"] = grant[2]
        with self._transaction() as (tickets, *_):
            ticket = tickets[number]
            task = ticket["task"]
            if concrete:
                if (not self.policy.request(self.actor, *grant)["allowed"]
                        or self.tracker_scope(tracker) != grant):
                    raise PermissionError("Incident export revoked")
                prior = tracker._load(task)
                if ("pending" in prior or "conflict" in prior
                        or ("issue" in ticket and prior.get("issue") != ticket["issue"])):
                    raise ValueError("Reconcile incident binding first")
            elif "destination" in ticket:
                raise PermissionError("Use the approved project tracker")
            record = tracker.sync(task, "Maintenance: " + ticket["signal"])
            if (not _positive(record.get("issue")) or "conflict" in record
                    or ticket.get("issue", record["issue"]) != record["issue"]):
                raise ValueError("Incident binding changed")
            ticket["issue"] = record["issue"]
            if ticket["state"] == "closed":
                if concrete:
                    change = record.get("production", record)
                    if (not ticket.get("verified") or not record.get("merged")
                            or change.get("pr") != ticket.get("pull_request")):
                        raise PermissionError("Missing matching repair merge")
                if record["state"] != "closed":
                    self._authorize()
                    if concrete and not self.policy.request(self.actor, *grant)["allowed"]:
                        raise PermissionError("Incident export revoked")
                    tracker.finish(task)
            elif record["state"] != "open":
                raise ValueError("Incident closed before repair verification")
            return record["issue"]

    def repair(self, number, diagnosis, pull_request, release, *, verify=None):
        with self._transaction() as (tickets, *_):
            ticket = tickets[number]
            if (
                ticket["state"] != "open"
                or diagnosis not in DEFECTS
                or not _positive(pull_request)
                or not isinstance(release, str)
                or not re.fullmatch("[0-9a-f]{64}", release)
                or release in (ticket["release"], ticket.get("fix"))
                or release in ticket.get("prior_fixes", [])
                or any(other["id"] != number and other["signal"] == ticket["signal"]
                       and other["state"] != "closed"
                       and release in (other["release"], other.get("fix"))
                       for other in tickets.values())
                or release != self.live()
            ):
                raise ValueError("Expected a newly deployed repair")
            if "destination" in ticket and "issue" not in ticket:
                raise PermissionError("Reconcile issue sync before repairing")
            if "issue" in ticket and (
                not verify or verify(ticket["task"], ticket["issue"], pull_request, release)
                is not True
            ):
                raise PermissionError("Confirm reviewed PR, gates and deployment receipt")
            if release != self.live():
                raise ValueError("Deployment changed during verification")
            self._authorize()
            if "fix" in ticket:
                ticket.setdefault("prior_fixes", []).append(ticket["fix"])
            ticket.pop("observed", None)
            ticket.update(
                verified="issue" in ticket,
                diagnosis=diagnosis, pull_request=pull_request, fix=release, state="verifying"
            )


def report(rows):
    """Summarize one coordinator-selected project. Do not export free text."""
    totals = {"tokens": 0, "cost_cents": 0, "human_minutes": 0}
    defects, checks = Counter(), Counter()
    for row in rows:
        for key in totals:
            value = row[key]
            if type(value) is not int or value < 0:
                raise ValueError("Invalid measurement")
            totals[key] += value
        if row.get("defect") is not None:
            if row["defect"] not in DEFECTS or row["check"] not in CHECKS:
                raise ValueError("Unknown classification")
            defects[row["defect"]] += 1
            checks[row["check"]] += 1
    return dict(
        totals,
        defects=dict(defects),
        detected_by=dict(checks),
        repeats={k: n - 1 for k, n in defects.items() if n > 1},
    )


class Experiments:
    """Trial only a local batch size using the same controlled cases."""

    def __init__(self):
        self.batch = 1
        self.history = []
        self._previous = []

    def trial(self, setting, proposed, evaluate):
        if setting != "batch" or not _positive(proposed) or proposed > 4:
            raise PermissionError("Outside local experiment scope, requires review")
        before = tuple(evaluate(self.batch))
        after = tuple(evaluate(proposed))
        if (
            not before
            or len(before) != len(after)
            or any(type(v) is not bool for v in before + after)
        ):
            raise ValueError("Expected paired pass/fail outcomes")
        old = self.batch
        regression = any(a and not b for a, b in zip(before, after))
        if not regression:
            self._previous.append(old)
            self.batch = proposed
        self.history.append(
            {
                "previous": old,
                "proposed": proposed,
                "before": sum(before),
                "after": sum(after),
                "cases": len(before),
                "outcome": "rolled_back" if regression else "applied",
            }
        )

    def revert(self):
        prior = self._previous.pop()
        self.history.append(
            {"previous": self.batch, "proposed": prior, "outcome": "reverted"}
        )
        self.batch = prior
