"""Trusted coordinator API. Actors are authenticated by the calling host."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager


@contextmanager
def _open(path):
    """Commit on success, roll back on error and always close the file."""
    with closing(sqlite3.connect(path)) as db, db:
        yield db


class DecisionStore:
    def __init__(self, policy):
        self.policy = policy
        self.db = policy.vault / "review.db"
        with _open(self.db) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS design(view TEXT, revision TEXT, author TEXT, reviewer TEXT, evidence TEXT, options TEXT, verification TEXT, PRIMARY KEY(view,revision))"
            )

            db.execute(
                "CREATE TABLE IF NOT EXISTS decisions(review TEXT, action TEXT, reference TEXT)"
            )

    def review_contract(self, author, reviewer, contract, report):
        """Record an independent review of one generated view via a trusted host."""
        inputs = dict(contract)
        revision = inputs.pop("revision")
        if fingerprint(inputs) != revision or any(
            item.get("unverified") for item in inputs["observed"]
        ):
            raise ValueError("Changed or unverified view")
        fields = ("risk", "evidence", "improvement", "verification", "disposition",
                  "cost", "performance", "security", "maintenance")
        if any(not isinstance(report.get(k), str) or not report[k].strip() for k in fields):
            raise ValueError("Complete the independent findings and trade-offs")
        self.review(author, reviewer, inputs["id"], revision,
                    json.dumps({k: report[k] for k in fields[:5]}, ensure_ascii=False),
                    json.dumps({k: report[k] for k in fields[5:]}, ensure_ascii=False),
                    report["verification"])

    def history(self, view, revision):
        record = self.findings(view, revision)
        with _open(self.db) as db:
            return [row[0] for row in db.execute(
                "SELECT action FROM decisions WHERE review=? ORDER BY rowid",
                (fingerprint(record),)
            )]

    def review(
        self, author, reviewer, view, revision, evidence, alternatives, verification
    ):
        if (
            not all(
                isinstance(v, str) and v.strip()
                for v in (
                    author,
                    reviewer,
                    view,
                    revision,
                    evidence,
                    alternatives,
                    verification,
                )
            )
            or author != author.strip() or reviewer != reviewer.strip()
            or author.casefold() == reviewer.casefold()
        ):
            raise PermissionError("Independent review and supporting evidence required")
        with _open(self.db) as db:
            db.execute(
                "INSERT OR REPLACE INTO design VALUES(?,?,?,?,?,?,?)",
                (
                    view,
                    revision,
                    author,
                    reviewer,
                    evidence,
                    alternatives,
                    verification,
                ),
            )

    def findings(self, view, revision):
        with _open(self.db) as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT * FROM design WHERE view=? AND revision=?", (view, revision)
            ).fetchone()
        return dict(row) if row else {}

    def decide(self, owner, view, revision, action):
        record = self.findings(view, revision)
        if not record or action not in ("approve", "defer", "revise"):
            raise ValueError("Missing review or unknown decision")
        method = self.policy.approve if action == "approve" else self.policy.revoke
        digest = fingerprint(record)
        result = method(owner, "architecture", view, digest)
        with _open(self.db) as db:
            db.execute("INSERT INTO decisions VALUES(?,?,?)",
                       (digest, action, result["reference"]))
        return result

    def check(self, owner, task, inputs):
        if not all(
            inputs.get(key) for key in ("scope", "views", "acceptance", "budget")
        ):
            raise ValueError("Complete scope, design, acceptance and budget required")
        pending = []
        for view, revision in inputs["views"].items():
            record = self.findings(view, revision)
            if (
                not record
                or not self.policy.request(
                    owner, "architecture", view, fingerprint(record)
                )["allowed"]
            ):
                pending.append(view)
        result = self.policy.request(owner, "task", task, fingerprint(inputs))
        return {
            "allowed": not pending and result["allowed"],
            "pending": pending,
            "task_approved": result["allowed"],
        }

    def authorize(self, owner, task, inputs):
        if self.check(owner, task, inputs)["pending"]:
            raise PermissionError("Missing current design approval")
        return self.policy.approve(owner, "task", task, fingerprint(inputs))


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
