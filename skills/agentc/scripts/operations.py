"""Local release checks and an isolated end-to-end rehearsal. No live credentials."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from xml.etree import ElementTree

import delivery
from monitoring import Monitor
from policy import Policy
import recovery
import quality


def installed(root, files):
    """Compare a complete installed directory without following package links."""
    try:
        delivery.verify_install(root, files)
        return True
    except (OSError, ValueError):
        return False


def _static_page(page, version):
    """Conservative text-only HTML subset for the built-in static staging target."""
    source = re.sub(r"\A\s*<!doctype html>", "", page, count=1, flags=re.I)
    if "<!" in source or "<?" in source or page.count("<") > 2048:
        return False
    try:
        root = ElementTree.fromstring("<page>" + source + "</page>")
    except ElementTree.ParseError:
        return False
    tags = {"html", "head", "title", "body", "main", "section", "article", "header",
            "footer", "h1", "h2", "h3", "p", "ul", "ol", "li", "strong", "em",
            "pre", "code", "br", "span", "div"}
    headings = []
    for node in root.iter():
        if node is root:
            continue
        if node.tag not in tags or node.attrib:
            return False
        if node.tag == "h1":
            headings.append(node.text)
    return headings == [f"Release {version}"]


class StaticChecks:
    """Operator-supplied page pin and transfer-size budget for a small offline site."""

    def __init__(self, index_sha256, *, max_bytes=262144):
        if (not re.fullmatch("[0-9a-f]{64}", index_sha256)
                or type(max_bytes) is not int or max_bytes <= 0):
            raise ValueError("Expected a reviewed page digest and a positive byte limit")
        self.pin = index_sha256
        self.limit = max_bytes

    def __call__(self, package):
        release = delivery.digest(package)
        data = delivery._verify(package, release)
        files = data["files"]
        page = files["index.html"]
        raw = page.encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            stage, restored = Path(tmp) / "stage", Path(tmp) / "clean"
            delivery.install(package, release, stage)
            delivery.install(package, release, restored)
            outcomes = {
                "integration": installed(stage, files)
                               and json.loads(files["config.json"]) == {"mode": "static"},
                "regression": delivery.digest(raw) == self.pin,
                "performance": len(raw) <= self.limit,
                "security": _static_page(page, data["version"]),
                "operations": installed(restored, files),
            }
        return dict(release=release, checks={k: "passed" if v else "failed"
                                            for k, v in outcomes.items()})


def stage_candidate(repository, version, policy, flow, task, provider, acceptance,
                    migration, checks, *, attempt):
    """Package a freshly verified staging-to-main candidate. Never publish or merge."""
    if not recovery.verify_receipt(policy, migration):
        raise PermissionError("Missing snapshot receipt in this project")

    def current():
        with policy._connect() as db:
            config = db.execute("SELECT version FROM config").fetchone()
        if not config:
            raise PermissionError("Missing project policy")
        return dict(flow.release_candidate(task), policy=config[0], acceptance=acceptance)

    revision = current()
    report = quality.verify(policy, revision, attempt, provider)
    if (report.get("mode") != "verified" or report.get("revision") != revision
            or report.get("merge_allowed") is not True):
        raise PermissionError("Release requires five verified checks on this merge candidate")
    package = delivery.stage(repository, version, report, migration, checks)
    if current() != revision:
        raise PermissionError("Release candidate or policy changed during staging")
    return package, report


def inspect_package(package, expected):
    """Show only metadata after verification against an independently held pin."""
    data = delivery._verify(package, expected)
    return dict(release=expected, mode=data.get("mode", "fixture"), version=data["version"],
                files=sorted(data["files"]), bytes=len(package),
                index_sha256=delivery.digest(data["files"]["index.html"].encode()))


def rehearse():
    """Exercise two local releases, a lost response, an outage and a scoped rollback."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        project = root / "demo"
        project.mkdir()
        actor = "demo-owner"
        policy = Policy(root / "coordinator", project)
        policy.configure(actor, "rehearsal-v1")
        source = project / "demo.db"
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("CREATE TABLE items(id INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO items VALUES(?)", [(1,), (2,)])
        original = delivery.digest(source.read_bytes())
        sql = "CREATE TABLE version_log(version INTEGER);"
        policy.approve(actor, "rehearsal", *recovery.snapshot_scope(source, sql))
        migration = recovery.rehearse_snapshot(policy, actor, source, sql)
        if (migration["status"] != "passed" or not migration["restored"]
                or original != delivery.digest(source.read_bytes())):
            raise RuntimeError("Database rehearsal failed")

        # The approvals, gate report and merges below exist only in this temporary project.
        artifacts = {}
        merges = []

        def health(path, release):
            return installed(path, artifacts[release])

        target = delivery.Target(policy, health=health)

        def deploy(version, interrupt=False):
            nonlocal target
            revision = {name: delivery.digest(f"{version}-{name}".encode())[:40]
                        for name in ("base", "head", "candidate")}
            revision.update(policy="demo", acceptance="demo")
            gates = dict(mode="fixture", revision=revision, merge_allowed=True,
                         gates=dict.fromkeys(delivery.GATES, "passed"))
            package = delivery.prepare(version, gates, dict.fromkeys(delivery.CHECKS, "passed"),
                                       migration)
            release = delivery.digest(package)
            expected = f"<!doctype html><title>Release {version}</title><h1>Release {version}</h1>"
            stage = StaticChecks(delivery.digest(expected.encode()))(package)
            if stage != dict(release=release, checks=dict.fromkeys(delivery.CHECKS, "passed")):
                raise RuntimeError("Static staging checks failed")
            artifacts[release] = json.loads(package)["files"]
            policy.approve(actor, "deploy", "test", release)

            def merge(candidate):
                if release in merges:
                    raise RuntimeError("Duplicate promotion")
                merges.append(release)
                return dict(parents=[candidate["base"], candidate["head"]],
                            merged=release[:40], version=version)

            try:
                target.deploy(actor, package, merge, interrupt=interrupt)
            except ConnectionError:
                if not interrupt:
                    raise
                target = delivery.Target(policy, health=health)
                target.deploy(actor, package, merge)
            else:
                if interrupt:
                    raise RuntimeError("Expected a simulated lost response")
            if target.live() != release or not health(target.active_path(), release):
                raise RuntimeError("Unhealthy deployment")
            return release

        first = deploy(1)
        second = deploy(2, interrupt=True)
        monitor = Monitor(policy, actor, target.live, ["availability"], 3600)
        policy.approve(actor, *monitor.scope)

        # A disposable serving directory is offline. The trusted deployment stays intact.
        serving = root / "offline"

        def available(release):
            return installed(serving, artifacts[release])

        number = monitor.probe("availability", available, event_id="outage-1")
        monitor.probe("availability", available, event_id="outage-2")
        monitor.probe("availability", available, event_id="outage-2")
        policy.approve(actor, "rollback", "test", second + "->" + first)
        target.rollback(actor, first)
        serving = target.active_path()
        if target.live() != first or not available(first):
            raise RuntimeError("Rollback verification failed")
        monitor.repair(number, "configuration", 1, first)
        monitor.probe("availability", available, event_id="recovered-1")
        tickets = monitor.tickets()
        if len(tickets) != 1 or tickets[0]["state"] != "closed" or tickets[0]["count"] != 2:
            raise RuntimeError("Incident verification failed")
        return dict(mode="fixture", status="passed", deployments=len(merges),
                    response_recovered=True, database_restored=True, rollback_verified=True,
                    incidents=len(tickets), failures=tickets[0]["count"], incident_closed=True)


def cli(argv):
    parser = argparse.ArgumentParser(prog="agentc release")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("rehearse", help="Run an offline disposable release rehearsal")
    inspect = commands.add_parser("inspect", help="Validate an approved local package")
    inspect.add_argument("package", type=Path)
    inspect.add_argument("--sha256", required=True)
    for command in (demo, inspect):
        command.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "rehearse":
            result = rehearse()
        else:
            if not args.package.is_file() or args.package.stat().st_size > 64 * 1024 * 1024:
                raise ValueError("Invalid package size")
            result = inspect_package(args.package.read_bytes(), args.sha256)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, sqlite3.Error):
        parser.error("تعذّر التحقق من الإصدار أو إتمام التجربة المحلية")
    if args.json:
        print(json.dumps(result))
    elif args.command == "rehearse":
        print("نجحت التجربة المحلية على إصدارين مؤقتين.")
        print("تمت استعادة قاعدة البيانات واستئناف النشر دون تكرار الدمج.")
        print("أُغلقت حادثة واحدة بعد التراجع وفحص سلامة الإصدار السابق.")
    else:
        print(f"الإصدار {result['version']} ({result['mode']})")
        print(result["release"])
        print("\n".join(result["files"]))
