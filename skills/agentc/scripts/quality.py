"""Five quality gates. The CLI reads fixtures. The operator API runs checks."""

import argparse
import hashlib
import json
import re
import tempfile
from types import SimpleNamespace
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
        or contract["developer"].casefold() == contract["evaluator"].casefold()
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


def reviewers(contract):
    roles = ["combined"] if contract["workflow"] == "pilot" else ["spec", "code"]
    if set(contract["risks"]) & {"auth", "access"}:
        roles.append("security")
    if "ui" in contract["risks"]:
        roles.append("ux")
    return roles


def review(contract, evidence, failed, advice, blockers):
    roles = reviewers(contract)
    sessions = {contract["developer"].casefold(), contract["evaluator"].casefold()}
    for role in roles:
        row = evidence.get("reviews", {}).get(role, {})
        session = row.get("session", "").strip().casefold()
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
    return _decide(args, contract, pin, external(args.evidence, args.project))


def _decide(args, contract, pin, evidence):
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


def isolated_check(files, command, timeout=10, *, executable=()):
    """Run a trusted single-process check against a private disposable copy."""
    import isolation

    with tempfile.TemporaryDirectory() as root:
        for name, content in files.items():
            path = Path(name)
            if path.is_absolute() or ".." in path.parts or str(path) != name:
                raise ValueError("Unsafe candidate path")
            target = Path(root) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            if name in executable:
                target.chmod(0o700)
        return isolation.run(root, command, timeout)["status"] == "passed"


class MissingObservation(ValueError):
    """The requested file or field is absent from the evaluated revision."""


def seal(policy, contract, before, reference, provider):
    """Exercise the baseline and reference independently before dispatch."""
    if not before or not reference or before == reference or provider.identity != contract["evaluator"]:
        raise PermissionError("Separate references and a trusted evaluator required")
    private = json.loads(json.dumps(contract))
    private["sources"] = [before, reference]
    for case in private["cases"]:
        try:
            case["before"] = provider.scenario(before, case["requirement"], case["data"])
        except MissingObservation:
            # Wrapping the expected value keeps absence distinct from any JSON expectation.
            case["before"] = {"agentc.missing": True, "expected": case["expected"]}
        case["reference"] = provider.scenario(reference, case["requirement"], case["data"])
    public = freeze(private)
    target = policy.vault / (public["acceptance"] + ".contract")
    with tempfile.NamedTemporaryFile(mode="w", dir=policy.vault, delete=False) as stream:
        json.dump(private, stream)
    Path(stream.name).replace(target)
    return public


def covers_task(policy, task):
    """A subscription task must match a sealed case in this project's vault."""
    pin = task.get("acceptance_pin")
    if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin):
        return False
    path = policy.vault / (pin + ".contract")
    if path.is_symlink() or not path.is_file():
        return False
    try:
        private = json.loads(path.read_text())
        public = freeze(private)
        return (public["acceptance"] == pin
                and public["requirements"][task["feature"]] == task["acceptance"])
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return False


def verify(policy, revision, attempt, provider):
    """Collect independent evidence against one current merged candidate."""
    pin = revision["acceptance"]
    if not re.fullmatch("[0-9a-f]{64}", pin) or type(attempt) is not int or not 1 <= attempt <= 3:
        raise ValueError("Invalid acceptance or attempt")
    contract = json.loads((policy.vault / (pin + ".contract")).read_text())
    if freeze(contract)["acceptance"] != pin or provider.identity != contract["evaluator"]:
        raise PermissionError("Stale acceptance or untrusted evaluator")
    if set(revision) != set(REVISION) or not all(v.strip() for v in revision.values()):
        raise ValueError("Missing revision")
    if provider.current() != revision:
        return {"status": "stale", "merge_allowed": False}
    candidate = revision["candidate"]
    checks = {}
    evidence = dict(checks=checks, evaluator=provider.identity, revision=revision.copy())
    names = [name for group in CHECKS.values() for name in group]
    names.append(PLATFORMS[contract["platform"]])
    for name in names:
        if name not in contract["exemptions"]:
            passed = provider.check(candidate, name) is True
            checks[name] = "passed" if passed else "failed"
    if contract["platform"] == "web" and hasattr(provider, "page_errors"):
        evidence["page_errors"] = provider.page_errors(candidate)
    if contract["preview"] and hasattr(provider, "preview"):
        with provider.preview(candidate) as preview:
            screenshot = preview.redacted_screenshot()
            if preview.isolated is True and isinstance(screenshot, bytes) and screenshot:
                evidence["preview"] = dict(
                    isolated=True, available=True, redacted=True,
                    screenshot_sha256=hashlib.sha256(screenshot).hexdigest(),
                )
        if "preview" in evidence:
            evidence["preview"]["removed"] = preview.removed is True
    try:
        evidence["outcomes"] = [
            provider.scenario(candidate, case["requirement"], case["data"])
            for case in contract["cases"]
        ]
    except MissingObservation:
        evidence["outcomes"] = None  # A missing candidate observation always fails acceptance.
    args = SimpleNamespace(attempt=attempt, **revision)
    result = _decide(args, contract, pin, evidence)
    if "review-deferred" not in result["failed"]["acceptance"]:
        evidence["reviews"] = {
            role: provider.review(candidate, role, contract["requirements"].copy())
            for role in reviewers(contract)
        }
        result = _decide(args, contract, pin, evidence)
    if provider.current() != revision:
        return {"status": "stale", "merge_allowed": False}
    status = "passed" if result["merge_allowed"] else "failed"
    mode = "fixture" if getattr(provider, "fixture_only", False) else "verified"
    return dict(result, mode=mode, audit=policy.record("check", status))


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
