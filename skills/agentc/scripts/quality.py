"""Offline evaluator for trusted, externally recorded AgentC quality fixtures."""

import argparse
import hashlib
import json
import re
from pathlib import Path


def external(path, project):
    path = path.resolve(strict=True)
    if path.is_relative_to(project.resolve(strict=True)) or not project.is_dir():
        raise ValueError
    return json.loads(path.read_text())


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def freeze(contract):
    if contract["platform"] not in PLATFORMS or type(contract["preview"]) is not bool:
        raise ValueError
    for key, reason in contract["exemptions"].items():
        if (
            key
            not in {
                "types",
                "build",
                "integration",
                "accessibility",
                "performance",
                "dependencies",
            }
            or not reason.strip()
        ):
            raise ValueError
    if (
        not contract["developer"].strip()
        or not contract["evaluator"].strip()
        or contract["developer"] != contract["developer"].strip()
        or contract["evaluator"] != contract["evaluator"].strip()
        or contract["developer"] == contract["evaluator"]
    ):
        raise ValueError
    if contract["workflow"] not in ("pilot", "full") or not set(contract["risks"]) <= {
        "auth",
        "access",
        "ui",
    }:
        raise ValueError
    requirements = contract["requirements"]
    cases = contract["cases"]
    if (
        not requirements
        or not all(k.strip() and v.strip() for k, v in requirements.items())
        or set(requirements) != {c["requirement"] for c in cases}
    ):
        raise ValueError
    for case in cases:
        if digest(case["before"]) == digest(case["expected"]) or digest(
            case["reference"]
        ) != digest(case["expected"]):
            raise ValueError
    return {"requirements": requirements, "acceptance": digest(contract)}


REVISION = ("head", "base", "candidate", "policy", "acceptance")
PLATFORMS = {
    "web": "browser",
    "cli": "command",
    "mobile": "device",
    "desktop": "desktop",
    "api": "request",
}
CHECKS = {
    "code": ("format", "lint", "types", "build"),
    "tests": ("unit", "integration", "regression"),
    "security": ("secrets", "dependencies"),
    "acceptance": (),
    "product": ("journey", "accessibility", "performance"),
}


def review(contract, evidence, failed, advice, blockers):
    roles = ["combined"] if contract["workflow"] == "pilot" else ["spec", "code"]
    if set(contract["risks"]) & {"auth", "access"}:
        roles.append("security")
    if "ui" in contract["risks"]:
        roles.append("ux")
    sessions = {contract["developer"], contract["evaluator"]}
    for role in roles:
        row = evidence.get("reviews", {}).get(role, {})
        session = row.get("session", "").strip()
        if not session or session in sessions:
            failed.append(role)
            continue
        sessions.add(session)
        if row.get("verdict") != "approved":
            failed.append(role)
        for finding in row["findings"]:
            ref = {"role": role, "requirement": finding["requirement"]}
            if ref["requirement"] not in contract["requirements"]:
                failed.append("invalid-review")
            elif finding["kind"] == "advice":
                advice.append(ref)
            elif (
                finding["kind"] == "blocker"
                and finding.get("evidence", "").strip()
                and finding.get("reproduce", "").strip()
            ):
                blockers.append(ref)
                failed.append(role)
            else:
                failed.append("invalid-review")


def evaluate(args, contract, pin):
    evidence = external(args.evidence, args.project)
    revision = {key: getattr(args, key) for key in REVISION}
    if not all(
        value and value.strip() for value in revision.values()
    ) or args.attempt not in range(1, 4):
        raise ValueError
    if evidence["revision"] != revision or pin != revision["acceptance"]:
        return {"status": "stale", "merge_allowed": False}
    checks = evidence["checks"]
    if evidence.get("evaluator") != contract["evaluator"]:
        return {"status": "untrusted", "merge_allowed": False}
    required = {
        **CHECKS,
        "product": (*CHECKS["product"], PLATFORMS[contract["platform"]]),
    }
    exemptions = contract["exemptions"]
    failed = {
        gate: [
            key for key in keys if key not in exemptions and checks.get(key) != "passed"
        ]
        for gate, keys in required.items()
    }
    expected = [case["expected"] for case in contract["cases"]]
    if (
        contract["platform"] == "web"
        and evidence.get("page_errors") != []
        and "browser" not in failed["product"]
    ):
        failed["product"].append("browser")
    screenshot = None
    if contract["preview"]:
        preview = evidence.get("preview", {})
        if all(
            preview.get(k) is True
            for k in ("isolated", "available", "removed", "redacted")
        ) and re.fullmatch("[0-9a-f]{64}", preview.get("screenshot_sha256", "")):
            screenshot = preview["screenshot_sha256"]
        else:
            failed["product"].append("preview")
    if (
        "AGENTC_TEST_SECRET=" in evidence.get("scan", "")
        and "secrets" not in failed["security"]
    ):
        failed["security"].append("secrets")
    advice, blockers = [], []
    if digest(evidence.get("outcomes")) != digest(expected):
        failed["acceptance"].append("hidden")
    if any(failed.values()):
        failed["acceptance"].append("review-deferred")
    else:
        review(contract, evidence, failed["acceptance"], advice, blockers)
    gates = {key: "failed" if errors else "passed" for key, errors in failed.items()}
    allowed = not any(failed.values())
    status = "passed" if allowed else "escalate" if args.attempt == 3 else "repair"
    return {
        "status": status,
        "gates": gates,
        "revision": revision,
        "failed": failed,
        "merge_allowed": allowed,
        "advice": advice,
        "blockers": blockers,
        "exemptions": exemptions,
        "screenshot_sha256": screenshot,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("freeze")
    run = actions.add_parser("evaluate")
    for key in REVISION:
        run.add_argument("--" + key, required=True)
    run.add_argument("--attempt", type=int, required=True)
    run.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    try:
        contract = external(args.contract, args.project)
        result = freeze(contract)
        if args.action == "evaluate":
            result = evaluate(args, contract, result["acceptance"])
    except (KeyError, ValueError, OSError, TypeError, AttributeError):
        result = {"merge_allowed": False, "status": "invalid"}
    print(json.dumps(dict(mode="fixture", **result)))


if __name__ == "__main__":
    main()
