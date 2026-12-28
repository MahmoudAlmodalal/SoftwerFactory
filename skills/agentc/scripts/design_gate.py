"""Trusted coordinator API. Actors are authenticated by the calling host."""

import hashlib
import json
import sqlite3


class DecisionStore:
    def __init__(self, policy):
        self.policy = policy
        self.db = policy.vault / "review.db"
        with sqlite3.connect(self.db) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS design(view TEXT, revision TEXT, author TEXT, reviewer TEXT, evidence TEXT, options TEXT, verification TEXT, PRIMARY KEY(view,revision))"
            )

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
            or author == reviewer
        ):
            raise PermissionError("Independent review and supporting evidence required")
        with sqlite3.connect(self.db) as db:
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
        with sqlite3.connect(self.db) as db:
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
        return method(owner, "architecture", view, fingerprint(record))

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
