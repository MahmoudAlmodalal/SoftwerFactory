"""Coordinator-side synthetic signals and disposable maintenance tracker."""

import re
import time
from collections import Counter
from copy import deepcopy

DEFECTS = {"regression", "configuration", "dependency"}
CHECKS = {"code", "tests", "security", "acceptance", "product", "monitoring"}


def _positive(n):
    return type(n) is int and n > 0


class Monitor:
    """live() is a trusted reader of this project's healthy deployment receipt."""

    def __init__(self, policy, actor, live, signals, retention, clock=time.monotonic):
        signals = frozenset(signals)
        if (
            not signals
            or not signals <= {"availability", "latency"}
            or not _positive(retention)
        ):
            raise ValueError("Invalid monitoring scope")
        self.policy, self.actor, self.live = policy, actor, live
        self.clock, self.retention, self.signals = clock, retention, signals
        self._tickets = {}
        self._next = 1

    @property
    def scope(self):
        return "monitor", ",".join(sorted(self.signals)), str(self.retention)

    def _expire(self):
        now = self.clock()
        self._tickets = {k: v for k, v in self._tickets.items() if v["expires"] > now}
        return now

    def tickets(self):
        self._expire()
        return deepcopy(list(self._tickets.values()))

    def observe(self, signal, release, status, details):
        # Drop all free-form payloads before constructing evidence.
        now = self._expire()
        if not self.policy.request(self.actor, *self.scope)["allowed"]:
            raise PermissionError("Monitoring disabled")
        if (
            signal not in self.signals
            or status not in ("failed", "healthy")
            or not re.fullmatch("[0-9a-f]{64}", release)
            or release != self.live()
        ):
            raise ValueError("Unexpected observation")
        for ticket in self._tickets.values():
            if (
                ticket["signal"] == signal
                and ticket["state"] == "verifying"
                and ticket["fix"] == release
            ):
                ticket.update(
                    state="closed" if status == "healthy" else "open", observed=status
                )
                if status == "failed":
                    ticket["count"] += 1
                return ticket["id"]
        if status == "healthy":
            return None
        for ticket in self._tickets.values():
            if (
                ticket["signal"] == signal
                and ticket["state"] == "open"
                and release in (ticket["release"], ticket.get("fix"))
            ):
                ticket["count"] += 1
                return ticket["id"]
        number = self._next
        self._next += 1
        self._tickets[number] = {
            "id": number,
            "release": release,
            "signal": signal,
            "count": 1,
            "state": "open",
            "expires": now + self.retention,
        }
        return number

    def repair(self, number, diagnosis, pull_request, release):
        self._expire()
        ticket = self._tickets[number]
        if (
            ticket["state"] != "open"
            or diagnosis not in DEFECTS
            or not _positive(pull_request)
            or not re.fullmatch("[0-9a-f]{64}", release)
            or release in (ticket["release"], ticket.get("fix"))
            or release != self.live()
        ):
            raise ValueError("Expected a newly deployed repair")
        ticket.update(
            diagnosis=diagnosis,
            pull_request=pull_request,
            fix=release,
            state="verifying",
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
