"""Disposable static-site release rehearsal. Only the coordinator supplies evidence."""

import hashlib
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

GATES = ("code", "tests", "security", "acceptance", "product")
CHECKS = ("integration", "regression", "performance", "security", "operations")


def digest(package):
    return hashlib.sha256(package).hexdigest()


def _hex(value, lengths=(40, 64)):
    if (
        not isinstance(value, str)
        or len(value) not in lengths
        or not re.fullmatch("[0-9a-f]+", value)
    ):
        raise ValueError("Invalid reference")
    return value


def _bundle(version, revision, migration):
    if type(version) is not int or not 1 <= version <= 999999:
        raise ValueError("Expected numeric fixture version")
    for name in ("base", "head", "candidate"):
        _hex(revision[name])
    for name in ("policy", "acceptance"):
        _hex(revision[name], (64,))
    _hex(migration["reference"], (32,))
    _hex(migration["revision"], (64,))
    for key in ("rows_before", "rows_after"):
        if type(migration[key]) is not int or migration[key] < 0:
            raise ValueError("Expected preserved items schema")
    return {
        "version": version,
        "revision": {
            name: revision[name]
            for name in ("head", "base", "candidate", "policy", "acceptance")
        },
        "migration": {
            name: migration[name]
            for name in ("reference", "revision", "rows_before", "rows_after")
        },
        "gates": dict.fromkeys(GATES, "passed"),
        "checks": dict.fromkeys(CHECKS, "passed"),
        "files": {
            "index.html": f"<!doctype html><title>Release {version}</title><h1>Release {version}</h1>",
            "config.json": '{"mode":"static"}',
            "LICENSE.txt": "Synthetic fixture distributed with AgentC under Apache-2.0. No third-party dependencies.",
            "NOTES.txt": f"Release {version} updates the visible version heading.",
            "README.txt": (
                "Copy files to an empty directory and open index.html in a browser. "
                "Check that the heading matches NOTES.txt. The single static page has "
                "no API, database or network dependency. The items migration is a separate rehearsal. "
                "Only local use is tested. Keep the package and approved SHA-256 separately. "
                "Restore by verifying the digest and reinstalling into a clean directory. "
                "Repeat the heading check after updates and retain the last working package."
            ),
        },
    }


def prepare(version, quality, checks, recovery):
    """Return the exact reviewable staging bytes, without private evaluator fields."""
    if (
        quality.get("mode") != "fixture"
        or quality.get("merge_allowed") is not True
        or quality.get("gates") != dict.fromkeys(GATES, "passed")
        or checks != dict.fromkeys(CHECKS, "passed")
        or recovery.get("status") != "passed"
        or recovery.get("target") != "sqlite:items"
        or recovery.get("backup_verified") is not True
        or recovery.get("restored") is not True
    ):
        raise ValueError("Missing release evidence")
    revision = quality["revision"].copy()
    for name in ("policy", "acceptance"):
        if not isinstance(revision[name], str) or not revision[name].strip():
            raise ValueError("Missing revision")
        revision[name] = digest(revision[name].encode())
    return json.dumps(_bundle(version, revision, recovery), sort_keys=True).encode()


# The supported deployable is a self-contained static site. Extra repository
# content (including secrets, CI and acceptance fixtures) never enters the bundle.
SITE_FILES = (
    "index.html", "README.md", "LICENSE", "NOTES.md", "TESTS.md",
    "ARCHITECTURE.md", "MAINTENANCE.md", "KNOWN-ISSUES.md",
)


def site(repository, commit):
    """Read only regular UTF-8 release files from a pinned Git commit."""
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", *args], cwd=repository, timeout=15
        )

    _hex(commit)
    files = {}
    for name in SITE_FILES:
        path = "handover/" + name
        entry = git("ls-tree", commit, "--", path).split()
        if not entry or entry[0] != b"100644" or entry[1] != b"blob":
            raise ValueError("Expected a regular handover file")
        if int(git("cat-file", "-s", entry[2])) > 2**20:
            raise ValueError("Handover file too large")
        files[name] = git("cat-file", "blob", entry[2]).decode("utf-8")
    return files


def _site_bundle(version, revision, migration, files):
    data = _bundle(version, revision, migration)
    if set(files) != set(SITE_FILES) or any(
        not isinstance(v, str) or not v.strip() or "\x00" in v
        or re.search(r"(?i)(?:BEGIN .*PRIVATE KEY|(?:token|password|secret)\s*[:=])", v)
        for v in files.values()
    ):
        raise ValueError("Unsafe handover")
    if f"<h1>Release {version}</h1>" not in files["index.html"]:
        raise ValueError("Missing version health marker")
    data.update(
        mode="verified", files={**files, "config.json": '{"mode":"static"}'}
    )
    return data


def stage(repository, version, quality, recovery, run_checks):
    """Run trusted staging checks on the exact bytes later reviewed and deployed."""
    if quality.get("mode") != "verified":
        raise ValueError("Expected independently verified gates")
    revision = quality["revision"].copy()
    if not re.fullmatch("[0-9a-f]{64}", revision["policy"]):
        revision["policy"] = digest(revision["policy"].encode())
    files = site(repository, revision["candidate"])
    if (
        quality.get("merge_allowed") is not True
        or quality.get("gates") != dict.fromkeys(GATES, "passed")
        or recovery.get("status") != "passed"
        or recovery.get("target") != "sqlite:items"
        or recovery.get("backup_verified") is not True
        or recovery.get("restored") is not True
    ):
        raise ValueError("Missing verified release evidence")
    package = json.dumps(
        _site_bundle(version, revision, recovery, files), sort_keys=True
    ).encode()
    receipt = run_checks(package)
    if receipt != {"release": digest(package), "checks": dict.fromkeys(CHECKS, "passed")}:
        raise ValueError("Staging failed or tested a different artifact")
    return package


def _verify(package, expected):
    if digest(package) != expected:
        raise ValueError("Artifact changed")
    try:
        data = json.loads(package)
        if data.get("mode") == "verified":
            files = {name: data["files"][name] for name in SITE_FILES}
            rebuilt = _site_bundle(data["version"], data["revision"], data["migration"], files)
        else:
            rebuilt = _bundle(data["version"], data["revision"], data["migration"])
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed handover") from exc
    if json.dumps(rebuilt, sort_keys=True).encode() != package:
        raise ValueError("Unexpected handover content")
    return rebuilt


def install(package, expected, destination):
    data = _verify(package, expected)
    root = Path(destination)
    root.mkdir()
    for name, content in data["files"].items():
        (root / name).write_text(content, encoding="utf-8")


def request_release(tracker, task, package, read_version, *, repository=None, policy=None):
    """Open the fixture release PR and defer its protected merge until approved."""
    release = digest(package)
    data = _verify(package, release)
    migration = data["migration"]
    verified = data.get("mode") == "verified"

    pins = {}
    if verified:
        revision = data["revision"]
        policy = revision["policy"] if policy is None else policy
        if policy != revision["policy"] and digest(policy.encode()) != revision["policy"]:
            raise ValueError("Policy revision changed")
        pins = dict(policy=policy, acceptance=revision["acceptance"])

    def verify_source(commit):
        if verified and (
            repository is None or site(repository, commit)
            != {name: data["files"][name] for name in SITE_FILES}
        ):
            raise ValueError("Handover does not match reviewed source")
        return read_version(commit)

    if verify_source(data["revision"]["candidate"]) != data["version"]:
        raise ValueError("Version changed")
    request = tracker.pull(
        task,
        "release",
        scope=(f"Release {data['version']} · see reviewed NOTES.md" if verified
               else data["files"]["NOTES.txt"]),
        evidence=f"SHA-256 {release} passed {', '.join(CHECKS)} and five quality gates.",
        risks=(
            f"SQLite rehearsal restored {migration['rows_before']} initial rows "
            f"after migration to {migration['rows_after']} rows."
        ),
        missing="Local rehearsal only. No production checks.",
    )
    revision = data["revision"]
    candidate = {key: revision[key] for key in ("head", "base", "candidate")}
    if (
        request["branch"] != "staging"
        or request["base"] != "main"
        or tracker.candidate(task) != candidate
    ):
        raise ValueError("Review updated staging candidate")

    def merge(approved):
        if approved != revision:
            raise ValueError("Release request mismatch")
        # Tracker verifies the merge commit's parents, tree and trusted checks.
        merged = tracker.merge(task, candidate, **pins)["merged"]
        return {
            "merged": merged,
            "parents": [candidate["base"], candidate["head"]],
            "version": verify_source(merged),
        }

    return merge


class Target:
    """SQLite test target and separate coordinator intent, scoped by Policy."""

    def __init__(self, policy):
        self.policy = policy
        self.path = policy.vault / "delivery.db"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS pending(release TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS deployments(
                    release TEXT, package BLOB, merged TEXT, operation TEXT, health TEXT);
            """
            )

    @staticmethod
    def _current(db):
        row = db.execute(
            "SELECT * FROM deployments ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        release, package, merged, operation, health = row
        data = _verify(package, release)
        if f'<h1>Release {data["version"]}</h1>' not in data["files"]["index.html"]:
            raise RuntimeError("Unhealthy test target")
        return {
            "release": release,
            "merged": merged,
            "operation": operation,
            "health": health,
        }

    def live(self):
        with closing(sqlite3.connect(self.path)) as db:
            receipt = self._current(db)
            if receipt and receipt["health"] == "passed":
                return receipt["release"]

    def _authorize(self, actor, operation, revision):
        decision = self.policy.request(actor, operation, "test", revision)
        if not decision["allowed"]:
            raise PermissionError(decision["reason"])

    def deploy(self, actor, package, merge, interrupt=False):
        release = digest(package)
        data = _verify(package, release)
        self._authorize(actor, "deploy", release)
        if not any(
            row["event"] == "migration"
            and row["reason"] == "passed"
            and row["reference"] == data["migration"]["reference"]
            for row in self.policy.audit()
        ):
            raise ValueError("Missing project migration receipt")
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                current = self._current(db)
                pending = db.execute("SELECT release FROM pending").fetchone()
                if pending and (
                    pending != (release,)
                    or not current
                    or current["release"] != release
                ):
                    raise RuntimeError("Unknown outcome, reconcile manually")
                if current and current["release"] == release:
                    db.execute("DELETE FROM pending")
                    return current
                if db.execute(
                    "SELECT 1 FROM deployments WHERE release=?", (release,)
                ).fetchone():
                    raise RuntimeError("Use scoped rollback")
                db.execute("INSERT INTO pending VALUES(?)", (release,))
            # Persist intent before the external boundary. Never repeat an uncertain merge.
            revision = data["revision"]
            result = merge(revision.copy())
            if (
                result["parents"] != [revision["base"], revision["head"]]
                or result["version"] != data["version"]
            ):
                raise ValueError("Merged source mismatch")
            merged = _hex(result["merged"])
            self._authorize(actor, "deploy", release)
            with db:
                db.execute(
                    "INSERT INTO deployments VALUES(?,?,?,'deploy','passed')",
                    (release, package, merged),
                )
                receipt = self._current(db)
            if interrupt:
                raise ConnectionError("Lost test target response")
            with db:
                db.execute("DELETE FROM pending WHERE release=?", (release,))
            return receipt

    def rollback(self, actor, release):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM pending").fetchone():
                raise RuntimeError("Unresolved deployment")
            current = self._current(db)
            row = db.execute(
                "SELECT package,merged FROM deployments WHERE release=? AND health='passed'",
                (release,),
            ).fetchone()
            if not current or not row or current["release"] == release:
                raise ValueError("Expected prior healthy release")
            self._authorize(actor, "rollback", current["release"] + "->" + release)
            db.execute(
                "INSERT INTO deployments VALUES(?,?,?,'rollback','passed')",
                (release, *row),
            )
            return self._current(db)
