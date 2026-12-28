"""Operator-only handoff from a reviewed subscription job to GitHub and AC-09."""

from pathlib import Path
from types import SimpleNamespace

import quality
import runtime
from tracker import Blocked


class Handoff:
    """Read receipts from the coordinator, never from a worker-supplied PR payload."""

    def __init__(self, args, broker, flow):
        self.args = SimpleNamespace(**dict(vars(args), action="status"))
        self.project = Path(args.project).resolve(strict=True)
        if flow.root.resolve().is_relative_to(self.project):
            raise ValueError("Keep GitHub state outside the project")
        self.broker = broker
        self.flow = flow

    def _accepted(self, task):
        state = runtime.runtime(self.args, broker=self.broker)
        row = state.get("tasks", {}).get(task)
        if not row or row["status"] != "passed" or not row["history"]:
            raise Blocked("Current approved runtime result required")
        entry = row["history"][-1]
        if entry.get("status") != "review" or not entry.get("reservation"):
            raise Blocked("No reviewed broker receipt")
        version = self.broker.approved_review(
            task, len(row["history"]), entry["reservation"], entry["sha256"])
        return state, entry, version

    def submit(self, task, *, scope, evidence, risks, missing):
        state, _, _ = self._accepted(task)
        return self.flow.submit(
            task, project=self.project, state=state,
            allowed_paths=self.broker.tasks[task]["allowed_paths"],
            scope=scope, evidence=evidence, risks=risks, missing=missing,
        )

    def _current(self, task):
        state, entry, policy = self._accepted(task)
        head = self.flow.submitted_head(task, entry["sha256"])
        candidate = self.flow.candidate(task)
        if candidate["head"] != head:
            raise Blocked("Candidate differs from the approved commit")
        pin = self.broker.tasks[task]["acceptance_pin"]
        return dict(candidate, policy=policy, acceptance=pin), len(state["tasks"][task]["history"])

    def current(self, task):
        return self._current(task)[0]

    def verify(self, task, provider, *, publish=False):
        """Evaluate the current merge candidate. Publishing requires an explicit opt-in."""
        revision, attempt = self._current(task)
        report = quality.verify(self.broker.policy, revision, attempt, provider)
        if report.get("revision") != revision or self.current(task) != revision:
            return {"status": "stale", "merge_allowed": False}
        if report.get("mode") != "verified":
            if publish is True:
                raise Blocked("Only verified evaluator results may be published")
            return dict(report, merge_allowed=False)
        if publish is True:
            receipt = self.flow.publish(task, report, revision["policy"], revision["acceptance"])
            return dict(report, publication=receipt)
        return report
