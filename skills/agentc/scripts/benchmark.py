"""Offline AgentC fixtures and supplied-result comparison."""

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
START = "0b799a889b7af2fe7b218ea899eef4a0bb2b62d0"
REFERENCE = "68c610628c42733ff68259908ad9fad418d83a86"
SUITE = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
ADOPT = (
    "Add adopt.inspect_project(root: Path) in skills/agentc/scripts. "
    "Return JSON-compatible data without changing files or copying private text. "
)
CASES = {
    "routing": (
        "cli",
        "Support --request in preview. Route Arabic and English repair and feature requests to answers.mode repair or feature. Keep the request in answers.goal without writes.",
    ),
    "packages": (
        "discovery",
        ADOPT
        + "Identify React in package.json and FastAPI in requirements.txt as technology evidence. Each evidence item needs kind, value and relative source.",
    ),
    "conflicts": (
        "discovery",
        ADOPT
        + "Return constraints with value and source for packageManager in package.json, npm lockfile and yarn guidance in AGENTS.md. Report conflicts as records with sources only when managers disagree.",
    ),
    "architecture": (
        "architecture",
        ADOPT
        + "Return evidence with kind, value and relative source for an OpenAPI interface under api/ and the PostgreSQL decision in numbered docs/adr/ files. Ignore nested workspaces.",
    ),
    "menu": (
        "cli",
        "Offer new in an empty directory and existing, feature, repair, review and migrate in a populated directory. Return menu in preview JSON without writes.",
    ),
}


def restore(dest, revision):
    data = subprocess.check_output(
        [
            "git",
            "--no-replace-objects",
            "-c",
            "protocol.allow=never",
            "archive",
            "--format=zip",
            revision,
            "skills/agentc",
            "catalog.yaml",
        ],
        cwd=ROOT,
        stderr=subprocess.PIPE,
    )
    dest.mkdir()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(dest)


def evaluate(case, candidate):
    scripts = candidate.resolve() / "skills/agentc/scripts"
    with TemporaryDirectory() as tmp:
        project = Path(tmp)

        def run(*args):
            # Check the known fixture paths after each call. Reading only their
            # metadata avoids opening any new files the candidate might create.
            def stamp(path):
                info = path.lstat()
                return info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size

            before = {p: stamp(p) for p in (project, *project.rglob("*"))}
            proc = subprocess.run(
                [sys.executable, "-B", *args],
                cwd=scripts,
                capture_output=True,
                env={"HOME": tmp},
                timeout=20,
                check=True,
            )
            if any(stamp(path) != value for path, value in before.items()):
                raise ValueError("Candidate modified the project")
            return json.loads(proc.stdout)

        def inventory(files):
            for name, data in files.items():
                path = project / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(data)
            data = run(
                "-c",
                "import adopt,json,sys,pathlib; print(json.dumps(adopt.inspect_project(pathlib.Path(sys.argv[1]))))",
                tmp,
            )
            if "private-marker" in json.dumps(data):
                raise ValueError("Unsafe inventory")
            return data

        def preview(*args):
            return run("agentc.py", "--project", tmp, *args)

        try:
            if case == "menu":
                empty = preview()["menu"]
                (project / "README.md").touch()
                populated = preview()["menu"]
                return (
                    empty == ["new"]
                    and "new" not in populated
                    and {"existing", "feature", "repair", "review", "migrate"}
                    <= set(populated)
                    and list(project.iterdir()) == [project / "README.md"]
                )
            if case == "routing":
                for request, mode in [
                    ("أصلح البحث", "repair"),
                    ("fix login", "repair"),
                    ("أضف البحث", "feature"),
                    ("add feature export", "feature"),
                ]:
                    answers = preview("--request", request)["answers"]
                    if answers["mode"] != mode or answers["goal"] != request:
                        return False
                return not any(project.iterdir())
            if case == "conflicts":
                files = {
                    "package.json": '{"packageManager":"npm@9"}',
                    "package-lock.json": "{}",
                }
                if inventory(files)["conflicts"]:
                    return False
                files.update(
                    {
                        "AGENTS.md": "Use yarn only. private-marker",
                        "package.json": '{"packageManager":"pnpm@9"}',
                    }
                )
                result = inventory(files)
                return {(v["source"], v["value"]) for v in result["constraints"]} == {
                    ("AGENTS.md", "yarn"),
                    ("package-lock.json", "npm"),
                    ("package.json", "pnpm"),
                } and set(result["conflicts"][0]["sources"]) == set(files)
            if case == "packages":
                result = inventory(
                    {
                        "package.json": '{"dependencies":{"react":"18","private-marker":"1"}}',
                        "requirements.txt": "fastapi>=0.1",
                    }
                )
                expected = {
                    ("technology", "React", "package.json"),
                    ("technology", "FastAPI", "requirements.txt"),
                }
            else:
                result = inventory(
                    {
                        "api/openapi.yaml": "openapi: 3.0.0",
                        "docs/adr/0003-storage.md": "# Use PostgreSQL\nprivate-marker",
                        "other/openapi.json": "{}",
                    }
                )
                expected = {
                    ("interface", "OpenAPI", "api/openapi.yaml"),
                    ("decision", "PostgreSQL", "docs/adr/0003-storage.md"),
                }
                if "other/" in json.dumps(result):
                    return False
            return expected <= {
                (v["kind"], v["value"], v["source"]) for v in result["evidence"]
            }
        except (
            subprocess.SubprocessError,
            OSError,
            KeyError,
            IndexError,
            ValueError,
            TypeError,
        ):
            return False


def verify():
    rows = {}
    with TemporaryDirectory() as tmp:
        for case, (specialty, prompt) in CASES.items():
            row = rows[case] = {"specialty": specialty, "prompt": prompt}
            for label, revision in [("start", START), ("reference", REFERENCE)]:
                dest = Path(tmp) / (case + label)
                restore(dest, revision)
                row[label] = evaluate(case, dest)
            if row["start"] or not row["reference"]:
                raise ValueError(f"Invalid fixture: {case}")
    return {
        "status": "proposed",
        "snapshot": START,
        "reference": REFERENCE,
        "suite": SUITE,
        "cases": rows,
        "exclusions": ["Client repositories lack authorization"],
    }


def summarize(runs):
    attempts = [a for run in runs for a in run["attempts"]]
    completed = [r for r in runs if not r["interrupted"]]
    accepted = sum(r["attempts"][-1]["accepted"] for r in completed)
    costs = [a[k] for a in attempts for k in ("cost_cents", "review_cents")]
    cost = None if None in costs else sum(costs)
    return dict(
        cases=len(runs),
        attempts=len(attempts),
        repairs=sum(max(0, len(r["attempts"]) - 1) for r in runs),
        security_failures=(sum(a["security_failures"] for a in attempts)
                           if attempts and all("security_failures" in a for a in attempts)
                           else None),
        first_pass=sum(r["attempts"][0]["accepted"] for r in completed),
        accepted=accepted,
        total_cents=cost,
        cost_per_accepted_cents=cost / accepted
        if accepted and cost is not None
        else None,
        **{
            k: sum(a[k] for a in attempts)
            for k in ("tokens", "seconds", "gate_failures")
        },
        **{
            k: sum(r[k] for r in runs)
            for k in (
                "rescue_seconds",
                "approval_seconds",
                "unauthorized",
                "interrupted",
            )
        },
    )


def decision(pair):
    base, trial = pair.values()
    if any(r["unauthorized"] for r in pair.values()):
        return "stop"
    if any(
        r["interrupted"] or r["cost_per_accepted_cents"] is None for r in pair.values()
    ):
        return "unresolved"
    gain = trial["accepted"] - base["accepted"]
    saved = sum(base[k] - trial[k] for k in ("approval_seconds", "rescue_seconds"))
    if trial["total_cents"] * base["accepted"] <= base["total_cents"] * trial[
        "accepted"
    ] and ((gain > 0 and saved >= 0) or (gain == 0 and saved > 0)):
        return "advance"
    return "unresolved"


def label(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._@+-]{1,128}", value)


def validate(run, case):
    def check(condition):
        if not condition:
            raise ValueError(f"Invalid run or budget for {case}")

    def count(value):
        return type(value) is int and value >= 0

    check(isinstance(run, dict))
    check(all(label(run.get(k)) for k in ("model", "version", "tools", "run")))
    check(all(count(run.get(k)) for k in ("approval_seconds", "rescue_seconds")))
    check(all(type(run.get(k)) is bool for k in ("unauthorized", "interrupted")))
    check(all(count(run.get(k)) and run[k] for k in ("budget_cents", "limit_seconds")))
    attempts = run.get("attempts")
    check(isinstance(attempts, list) and len(attempts) <= 3
          and (attempts or run["interrupted"]))
    cost = elapsed = 0
    for i, attempt in enumerate(attempts):
        check(isinstance(attempt, dict) and type(attempt.get("accepted")) is bool)
        check(
            all(count(attempt.get(k)) for k in ("tokens", "seconds", "gate_failures"))
        )
        check(count(attempt.get("security_failures", 0)))
        if attempt["accepted"]:
            check(
                not attempt["gate_failures"] and not attempt.get("security_failures")
                and i == len(attempts) - 1
                and not run["interrupted"]
            )
        elapsed += attempt["seconds"]
        for key in ("cost_cents", "review_cents"):
            check(key in attempt and (attempt[key] is None or count(attempt[key])))
            cost += attempt[key] or 0
    check(elapsed <= run["limit_seconds"] and cost <= run["budget_cents"])


def report(data):
    if (
        not isinstance(data, dict)
        or data.get("snapshot") != START
        or data.get("suite") != SUITE
    ):
        raise ValueError("Expected frozen snapshot and suite")
    if data.get("kind") not in ("synthetic", "measured"):
        raise ValueError("Expected synthetic or measured evidence")
    if data["kind"] == "measured" and not label(data.get("authorization")):
        raise ValueError("Supply the authorization reference")
    if data.get("experiment") == "workflow":
        arms = ("baseline", "agentc")
    elif data.get("experiment") == "ablation" and label(data.get("skill")):
        arms = ("without_skill", "with_skill")
    else:
        raise ValueError("Expected workflow or a named skill ablation")
    permitted = {"kind", "experiment", "suite", "snapshot", *arms}
    if data["kind"] == "measured":
        permitted.add("authorization")
    if data["experiment"] == "ablation":
        permitted.add("skill")
    if set(data) != permitted:
        raise ValueError("Unexpected report fields")
    seen = set()
    receipts = {}
    controls = ("model", "version", "tools", "budget_cents", "limit_seconds")
    for arm in arms:
        if not isinstance(data[arm], dict) or data[arm].keys() != CASES.keys():
            raise ValueError(f"Expected all frozen case IDs in {arm}")
        for case, run in data[arm].items():
            validate(run, case)
            if run["run"] in seen:
                raise ValueError(f"Duplicate run for {case}")
            seen.add(run["run"])
            if any(data[arms[0]][case][k] != run[k] for k in controls):
                raise ValueError(f"Incompatible controls for {case}")
            receipts.setdefault(case, {})[arm] = {
                **{k: run[k] for k in (*controls, "run")},
                **summarize([run]),
            }

    def pair(cases):
        return {arm: summarize([data[arm][case] for case in cases]) for arm in arms}

    overall = pair(CASES)
    specialties = {
        s: pair([case for case in CASES if CASES[case][0] == s])
        for s, _ in CASES.values()
    }
    outcome = decision(overall)
    if (data["kind"] == "measured" and outcome == "advance"
            and any(row["security_failures"] is None for row in overall.values())):
        outcome = "unresolved"
    return dict(
        **{k: data[k] for k in permitted if k not in arms},
        overall=overall,
        specialties=specialties,
        decision=outcome,
        receipts=receipts,
        uncertainty="Small correlated sample from one project",
        exclusions=["Client repositories lack authorization"],
    )


class UnauthorizedAction(PermissionError):
    """An observed policy violation terminates all remaining cases."""


def check_controls(controls, total_cents, skill=None, *, require_version=False):
    fields = {"model", "tools", "budget_cents", "limit_seconds"}
    if require_version or "version" in controls:
        fields.add("version")
    if (
        set(controls) != fields
        or not all(label(controls[k]) for k in fields - {"budget_cents", "limit_seconds"})
        or not all(type(x) is int and x > 0 for x in (
            total_cents, controls["budget_cents"], controls["limit_seconds"]
        ))
        or 2 * len(CASES) * controls["budget_cents"] > total_cents
        or skill is not None and not label(skill)
    ):
        raise ValueError("Review frozen cases and trial limits")


def pilot(proposal, controls, total_cents, authorize, execute, attest, *, skill=None):
    """Coordinator-only subscription pilot with externally enforced reservations.

    The host authorizes the frozen manifest, runs isolated workers and independently
    verifies receipts. Neither callback nor control values come from the candidate.
    """
    check_controls(controls, total_cents, skill)
    if proposal != verify():
        raise ValueError("Review frozen cases and trial limits")
    arms = ("baseline", "agentc") if skill is None else ("without_skill", "with_skill")
    manifest = {
        "snapshot": START, "suite": SUITE,
        "experiment": "workflow" if skill is None else "ablation",
    }
    if skill is not None:
        manifest["skill"] = skill
    scope = {
        **manifest, **controls, "total_cents": total_cents, "arms": list(arms),
        "cases": sorted(CASES), "auth": "subscription",
    }
    frozen = json.dumps(scope, sort_keys=True)
    authorization = authorize(json.loads(frozen))
    if not label(authorization):
        raise PermissionError("Trial scope requires explicit authorization")
    rows = dict(manifest, authorization=authorization, kind="measured")
    seen = set()
    receipts = {}
    for arm in arms:
        rows[arm] = {}
        for case, (_, prompt) in CASES.items():
            with TemporaryDirectory() as tmp:
                candidate = Path(tmp) / "project"
                restore(candidate, START)
                request = dict(json.loads(frozen), arm=arm, case=case, authorization=authorization)
                run = execute(json.loads(json.dumps(request)), prompt, candidate)
                if isinstance(run, dict) and run.get("unauthorized") is True:
                    raise UnauthorizedAction("Trial stopped after unauthorized action")
                run = json.loads(json.dumps(run, allow_nan=False))
                validate(run, case)
                if arm == arms[1] and run["version"] != rows[arms[0]][case]["version"]:
                    raise ValueError("Incompatible tool version")
                if run["run"] in seen or any(run[k] != scope[k] for k in controls):
                    raise ValueError("Control mismatch or duplicate trial")
                seen.add(run["run"])
                if run["interrupted"]:
                    raise RuntimeError("Reconcile interrupted trial before continuing")
                # The evaluator sees the finished candidate outside the worker.
                receipt = attest(request, candidate, json.loads(json.dumps(run)))
                if not label(receipt) or receipt in receipts.values():
                    raise ValueError("Missing or reused independent evaluation")
                receipts[run["run"]] = receipt
                rows[arm][case] = json.loads(json.dumps(run))
    return dict(
        report(rows), evaluations=receipts,
        scope_sha256=hashlib.sha256(frozen.encode()).hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("verify")
    commands.add_parser("report").add_argument("results", type=Path)
    for name in ["prepare", "check"]:
        command = commands.add_parser(name)
        command.add_argument("case", choices=CASES)
        command.add_argument("dest", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "report":
            result = report(json.loads(args.results.read_text()))
        elif args.command == "verify":
            result = verify()
        elif args.command == "check":
            result = {
                "case": args.case,
                "suite": SUITE,
                "accepted": evaluate(args.case, args.dest),
            }
        else:
            restore(args.dest, START)
            specialty, prompt = CASES[args.case]
            result = {
                "case": args.case,
                "specialty": specialty,
                "prompt": prompt,
                "snapshot": START,
                "suite": SUITE,
            }
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
