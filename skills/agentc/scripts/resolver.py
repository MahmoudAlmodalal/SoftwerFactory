"""Read-only skill discovery and explicit, pinned project installation."""

import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.parse
import urllib.request
from contextlib import ExitStack
from copy import deepcopy

import yaml

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")
MAX_BYTES = 4_000_000


def snapshot(folder):
    """Fingerprint every byte that would be installed, including references."""
    files = {}
    size = 0
    for p in sorted(folder.rglob("*")):
        if p.is_symlink():
            raise ValueError("symlink in skill")
        if p.is_dir():
            continue
        size += p.stat().st_size
        if not p.is_file() or len(files) >= 200 or size > MAX_BYTES:
            raise ValueError("unsupported skill size or file type")
        files[p.relative_to(folder).as_posix()] = p.read_bytes()
    if "SKILL.md" not in files:
        raise ValueError("missing SKILL.md")
    parts = files["SKILL.md"].decode().split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError("invalid frontmatter")
    meta = yaml.safe_load(parts[1])
    if (
        not isinstance(meta, dict)
        or meta.get("name") != folder.name
        or not meta.get("description")
    ):
        raise ValueError("skill identity mismatch")
    hashes = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    return digest, files


def inventory(home):
    roots = [home / host / "skills" for host in (".agents", ".codex", ".claude")]
    roots.extend(sorted((home / ".codex/plugins/cache").glob("*/*/*/skills")))
    roots.append(home / ".config/agentc/candidates")
    found = {}
    for root in roots:
        for path in sorted(root.glob("*/SKILL.md")):
            name = path.parent.name
            if SLUG.fullmatch(name):
                found.setdefault(name, path.parent)
    return found


def author(root, home, name, description, instructions):
    """Stage an operator-authored draft without registering it with either host."""
    if not SLUG.fullmatch(name) or name in inventory(home):
        raise ValueError("Expected a missing skill name")
    if not description.strip() or not instructions.strip():
        raise ValueError("Missing description or instructions")
    folder = home / ".config/agentc/candidates" / name
    check_path(home, folder)
    if folder.resolve().is_relative_to(root.resolve()):
        raise ValueError("Candidate storage must be external")
    header = yaml.safe_dump(
        {"name": name, "description": description}, allow_unicode=True
    )
    folder.mkdir(parents=True, mode=0o700)
    try:
        (folder / "SKILL.md").write_text(f"---\n{header}---\n{instructions}\n")
        digest, _ = snapshot(folder)
    except Exception:
        shutil.rmtree(folder)
        raise
    return {"id": name, "status": "candidate", "sha256": digest}


def search(term, home, online=False):
    """Search only explicit terms. Never transmit the interview or install hits."""
    term = term.strip()
    if not re.fullmatch(r"[\w .+-]{2,64}", term):
        raise ValueError("Use a short public technology name")
    result = {"local": [n for n in inventory(home) if term.casefold() in n.casefold()]}
    if result["local"]:
        return result
    request = {"gap": term, "sources": ["local"], "status": "missing"}
    result["request"] = request
    if online:
        request["sources"].append("github")
        query = urllib.parse.urlencode({"q": term + " agent skills", "per_page": 10})
        req = urllib.request.Request(
            "https://api.github.com/search/repositories?" + query,
            headers={"User-Agent": "AgentC-discovery"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as response:
                hits = json.load(response)["items"]
            result["unverified"] = [
                {
                    "source": r["html_url"],
                    "license": (r.get("license") or {}).get("spdx_id"),
                    "updated": r.get("pushed_at"),
                }
                for r in hits
                if not r.get("archived")
            ]
            if result["unverified"]:
                request["status"] = "discovered"
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            request["status"] = "search-failed"
    return result


def safe_policy(root, home):
    path = home / ".config/agentc/approvals.json"
    if not path.exists():
        return {}
    if path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError("Approvals must be outside the project")
    return json.loads(path.read_text())


LICENSES = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"}
CAPABILITIES = {
    "read",
    "write",
    "network",
    "execute",
    "dependencies",
    "delete",
    "release",
}


def _tool_access(files):
    meta = yaml.safe_load(files["SKILL.md"].decode().split("---", 2)[1])
    return any(meta.get(key) for key in ("allowed-tools", "tools", "hooks"))


def _external_snapshot(root, home, folder):
    check_path(home, folder)
    if folder.resolve().is_relative_to(root.resolve()):
        raise ValueError("Inspect skills outside the project")
    return snapshot(folder)


def verify(root, home, name, stack):
    """Compare inert bytes with an operator-maintained local revision mirror."""
    if not SLUG.fullmatch(name):
        raise ValueError("Invalid skill name")
    folder = inventory(home).get(name)
    rule = safe_policy(root, home).get(name, {})
    if not folder:
        raise ValueError("Missing package")
    digest, files = _external_snapshot(root, home, folder)
    return _verify(root, home, name, stack, digest, files, rule)


def _verify(root, home, name, stack, digest, files, rule):
    if not rule.get("source") or not re.fullmatch(
        "[a-f0-9]{40}", rule.get("commit", "")
    ):
        raise ValueError("Missing source pin")
    mirror = home / ".config/agentc/sources" / rule["commit"] / name
    if digest != _external_snapshot(root, home, mirror)[0]:
        raise ValueError("Source revision mismatch")
    license_id = rule.get("license")
    if (
        license_id not in LICENSES
        or "SPDX-License-Identifier: " + license_id
        not in files.get("LICENSE", b"").decode().splitlines()
    ):
        raise ValueError("Unsupported or mismatched license")
    manifest = json.loads(files.get("agentc.json", b"{}"))
    if not isinstance(manifest, dict) or not stack or manifest.get("stack") != stack:
        raise ValueError("Incompatible stack")
    capabilities = manifest.get("capabilities")
    if (
        not isinstance(capabilities, list)
        or not capabilities
        or not set(capabilities) <= CAPABILITIES
    ):
        raise ValueError("Unknown capabilities")
    if _tool_access(files) or any(
        not f.endswith((".md", ".txt")) and f not in ("LICENSE", "agentc.json")
        for f in files
    ):
        capabilities = [*capabilities, "execute"]
    return {
        "id": name,
        "status": "verified",
        "source": rule["source"],
        "commit": rule["commit"],
        "license": license_id,
        "sha256": digest,
        "stack": stack,
        "capabilities": sorted(set(capabilities)),
        "responsibility": rule["responsibility"],
    }


def entitled(rule, digest, resp):
    return (
        isinstance(rule, dict)
        and rule.get("sha256") == digest
        and rule.get("responsibility") == resp
        and rule.get("tested") is True
        and rule.get("risk") in ("low", "medium", "high")
        and (rule.get("risk") == "low" or rule.get("approved") is True)
        and rule.get("license") in LICENSES
        and bool(rule.get("source"))
        and bool(re.fullmatch(r"[a-f0-9]{40}", str(rule.get("commit", ""))))
    )


def _decision(root, home, folder, stack, responsibility, digest, files, rule):
    name = folder.name
    pending = {"sha256": digest, "status": "needs-review"}
    authored = folder == home / ".config/agentc/candidates" / name
    if not rule:
        return {**pending, "status": "candidate"} if authored else pending
    # Existing single-document attestations carry an operator-assessed risk.
    if (
        not authored
        and set(files) == {"SKILL.md"}
        and not _tool_access(files)
        and "comparison" not in rule
    ):
        if entitled(rule, digest, responsibility) and rule.get("stack", stack) == stack:
            return {**pending, "risk": rule["risk"], "status": "eligible"}
        return pending
    try:
        verified = _verify(root, home, name, stack, digest, files, rule)
        if verified["sha256"] != digest or verified["responsibility"] != responsibility:
            raise ValueError("Candidate mismatch")
        caps = set(verified["capabilities"])
        risk = (
            "high"
            if caps - {"read", "write"}
            else "medium"
            if "write" in caps
            else "low"
        )
        pending.update(
            risk=risk,
            capabilities=sorted(caps),
            approval={"low": "automatic", "medium": "first-use", "high": "explicit"}[
                risk
            ],
        )
        report = rule.get("comparison")
        if not report:
            return {**pending, "status": "verified"}
        if (
            report["candidate"] != verified
            or report["responsibility"] != responsibility
            or any(
                not re.fullmatch("[a-f0-9]{64}", case.get("case_sha256", ""))
                for case in report["variants"]["baseline"].values()
            )
            or evaluate(report)["recommendation"] != name
            or not any(case["passed"] for case in report["variants"][name].values())
            or any(
                case["passed"] and not report["variants"][name][key]["passed"]
                for key, case in report["variants"]["baseline"].items()
            )
        ):
            raise ValueError("Comparison failed")
        if risk == "low" or rule.get("approved") is True:
            pending["status"] = "eligible"
        return pending
    except (OSError, KeyError, ValueError, TypeError, AttributeError, yaml.YAMLError):
        return {**pending, "status": "rejected"}


def active(plan, root, home):
    """Recheck current policy and host content before each use."""
    return resolve(plan, root, home)["activated"]


def task_pins(resolution, required):
    """Pin only content activated from current external evidence on both hosts."""
    return {
        entry["id"]: entry["sha256"] for entry in resolution["matches"]
        if entry["id"] in required and entry.get("installation") == "active"
        and entry["status"] == "eligible"
    }


def check_task(plan, root, home, task):
    """Re-resolve immediately before handing skill content to a worker."""
    required = task["skills"]
    current = task_pins(resolve(plan, root, home), required)
    if set(current) != set(required) or current != task["skill_pins"]:
        raise PermissionError("Missing, changed or unapproved skill")
    return current


def _lock_entry(rule, decision, stack):
    return {
        **{k: rule[k] for k in ("source", "commit", "license", "responsibility")},
        "sha256": decision["sha256"],
        "risk": decision["risk"],
        "stack": stack,
    }


def _activation(root, matches, policy):
    lock = root / ".agentc/skills.lock"
    check_path(root, lock)
    entries = json.loads(lock.read_text()) if lock.exists() else {}
    activated = []
    for item in matches:
        name = item["id"]
        if name not in entries or not SLUG.fullmatch(name):
            continue
        dest = root / ".agents/skills" / name
        alias = root / ".claude/skills" / name
        item["installation"] = "drift"
        try:
            check_path(root, dest)
            check_path(root, alias.parent)
            if (
                not alias.is_symlink()
                or alias.resolve() != dest
                or snapshot(dest)[0] != entries[name].get("sha256")
            ):
                continue
        except (OSError, RuntimeError, ValueError, yaml.YAMLError):
            continue
        item["installation"] = "inactive"
        if item["status"] == "eligible" and entries[name] == _lock_entry(
            policy[name], item, item["stack"]
        ):
            item["installation"] = "active"
            activated.append(name)
    return activated


def resolve(plan, root, home):
    found = inventory(home)
    policy = safe_policy(root, home)
    matches = []
    alternate_checks = []

    def inspect(entry):
        name = entry["id"]
        if name not in found:
            return {"status": "not-found"}
        try:
            digest, files = _external_snapshot(root, home, found[name])
        except (ValueError, OSError, yaml.YAMLError):
            return {"status": "invalid-package"}
        return _decision(
            root,
            home,
            found[name],
            plan.get("stack"),
            entry["responsibility"],
            digest,
            files,
            policy.get(name),
        )

    choices = []
    seen = set()
    for entry in plan["proposals"]:
        if entry["kind"] == "skill":
            if entry["responsibility"] in seen:
                plan["alternatives"].append(entry)
                continue
            seen.add(entry["responsibility"])
        choices.append(entry)
    plan["proposals"] = choices

    def explain(entry, result):
        return {
            **result,
            "id": entry["id"],
            "responsibility": entry["responsibility"],
            "reason": entry.get("reason"),
            "stack": plan.get("stack"),
        }

    for i, entry in enumerate(choices):
        if entry["kind"] != "skill":
            continue
        result = inspect(entry)
        for j, other in enumerate(plan["alternatives"]):
            if (
                other["kind"] != "skill"
                or other["responsibility"] != entry["responsibility"]
            ):
                continue
            check = inspect(other)
            if result["status"] != "eligible" and check["status"] == "eligible":
                plan["proposals"][i], plan["alternatives"][j] = other, entry
                entry, other = other, entry
                result, check = check, result
            alternate_checks.append(explain(other, check))
        matches.append(explain(entry, result))
    gaps = {}
    for cat in plan["gaps"]:
        if not isinstance(cat, str):
            raise TypeError("Invalid category")
        terms = {cat.casefold(), *cat.casefold().split("-")}
        gaps[cat] = [n for n in found if any(t in n for t in terms if len(t) > 2)]
    for r in matches:
        if r["status"] == "not-found":
            gaps.setdefault(r["id"], [])
    plan["activated"] = _activation(root, matches, policy)
    return {
        "activated": plan["activated"],
        "matches": matches,
        "alternatives": alternate_checks,
        "local_gap_candidates": gaps,
        "requests": [
            {
                "gap": k,
                "sources": ["local"],
                "status": "discovered" if v else "missing",
                "category": k,
                "query": f"{k} agent skill SKILL.md",
                "local": v,
            }
            for k, v in gaps.items()
        ],
    }


def compare(verified, cases, model, limit, run):
    """Run a trusted, caller-supplied evaluator on independent copies of each case."""
    name = verified["id"]
    if name == "baseline" or not cases or not model or type(limit) != int or limit <= 0:
        raise ValueError("Invalid comparison configuration")
    case_ids = {
        key: hashlib.sha256(json.dumps(case, sort_keys=True, allow_nan=False).encode()).hexdigest()
        for key, case in cases.items()
    }
    variants = {}
    for variant, skill in (("baseline", None), (name, verified)):
        variants[variant] = {
            key: dict(run(deepcopy(case), deepcopy(skill), model, limit),
                      case_sha256=case_ids[key])
            for key, case in cases.items()
        }
    report = {
        "responsibility": verified["responsibility"],
        "candidate": verified,
        "model": model,
        "tokens_per_case": limit,
        "variants": variants,
    }
    evaluate(report)
    return report


def evaluate(report):
    """Rank results for the same cases, model and budget. Never issue approvals."""
    variants = report["variants"]
    control = variants.get("baseline")
    if (
        not control
        or len(variants) < 2
        or not report.get("model")
        or not report.get("responsibility")
    ):
        raise ValueError("Expected baseline, model, responsibility and a comparison")
    limit = report["tokens_per_case"]
    if type(limit) != int or limit <= 0:
        raise ValueError("Invalid budget")
    scores = []
    for name, cases in variants.items():
        if set(cases) != set(control):
            raise ValueError("All variants need identical case IDs")
        for key, case in cases.items():
            if case.get("case_sha256") != control[key].get("case_sha256"):
                raise ValueError("All variants need identical case content")
            if (
                case.get("tokens_per_case", limit) != limit
                or case.get("model", report["model"]) != report["model"]
                or type(case["passed"]) != bool
                or type(case["tokens"]) != int
                or not 0 <= case["tokens"] <= limit
            ):
                raise ValueError("Invalid result or budget exceeded")
        scores.append(
            {
                "id": name,
                "passed": sum(c["passed"] for c in cases.values()),
                "tokens": sum(c["tokens"] for c in cases.values()),
            }
        )
    scores.sort(key=lambda v: (-v["passed"], v["tokens"], v["id"] != "baseline"))
    return {
        "responsibility": report["responsibility"],
        "cases": len(control),
        "ranking": scores,
        "recommendation": scores[0]["id"],
        "approved": False,
    }


def check_path(root, path):
    if not path.is_relative_to(root):
        raise ValueError("Outside project")
    for part in path.relative_to(root).parts:
        root = root / part
        if root.is_symlink():
            raise ValueError("Symlinked destination")


def install(plan, root, home, names, *, update=False):
    """Only materialize explicitly requested, externally attested snapshots."""
    if not names or len(set(names)) != len(names):
        raise ValueError("Specify unique skill IDs")
    lock = root / ".agentc/skills.lock"
    check_path(root, lock)
    old = json.loads(lock.read_text()) if lock.exists() else {}
    found = inventory(home)
    policy = safe_policy(root, home)
    selected = {x["id"]: x for x in plan["proposals"] if x["kind"] == "skill"}
    pending = []
    for name in names:
        if not SLUG.fullmatch(name) or name not in selected or name not in found:
            raise ValueError(f"Not a local, selected skill: {name}")
        item = selected[name]
        digest, files = _external_snapshot(root, home, found[name])
        rule = policy.get(name)
        decision = _decision(
            root,
            home,
            found[name],
            plan.get("stack"),
            item["responsibility"],
            digest,
            files,
            rule,
        )
        if decision["status"] != "eligible":
            raise ValueError(f"Missing approval or changed package: {name}")
        rule = _lock_entry(rule, decision, plan.get("stack"))
        if any(
            r["responsibility"] == item["responsibility"] and k != name
            for k, r in old.items()
        ):
            raise ValueError("Responsibility already installed")
        dest = root / ".agents/skills" / name
        alias = root / ".claude/skills" / name
        check_path(root, dest)
        check_path(root, alias.parent)
        previous = old.get(name)
        if previous or dest.exists() or alias.is_symlink() or alias.exists():
            if not (
                previous
                and alias.is_symlink()
                and alias.resolve() == dest
                and dest.is_dir()
                and snapshot(dest)[0] == previous["sha256"]
                and previous["responsibility"] == item["responsibility"]
            ):
                raise ValueError(f"Existing installation differs: {name}")
            if (
                previous["source"] == rule["source"]
                and previous["commit"] == rule["commit"]
                and previous["sha256"] != digest
            ):
                raise ValueError("Source revision changed in place")
            if previous == rule:
                continue
            if not update:
                raise ValueError("Explicit update required")
        elif update:
            raise ValueError("Cannot update a missing installation")
        pending.append((dest, alias, files, previous))
        old[name] = rule
    if not pending:
        return names
    lock.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=lock.parent) as tmp:
        stage = lock.parent / tmp
        next_lock = stage / "skills.lock"
        next_lock.write_text(json.dumps(old, ensure_ascii=False, indent=2))
        for dest, _, files, _ in pending:
            candidate = stage / "next" / dest.name
            for rel, data in files.items():
                file = candidate / rel
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_bytes(data)
            if snapshot(candidate)[0] != old[dest.name]["sha256"]:
                raise ValueError("Staged package differs")

        with ExitStack() as rollback:
            for dest, alias, _, previous in pending:
                dest.parent.mkdir(parents=True, exist_ok=True)
                if previous:
                    backup = stage / "previous" / dest.name
                    backup.parent.mkdir(exist_ok=True)
                    dest.rename(backup)
                    rollback.callback(backup.rename, dest)
                    if snapshot(backup)[0] != previous["sha256"]:
                        raise ValueError("Skill changed during update")
                (stage / "next" / dest.name).rename(dest)
                rollback.callback(shutil.rmtree, dest)
                if not previous:
                    alias.parent.mkdir(parents=True, exist_ok=True)
                    alias.symlink_to(
                        os.path.relpath(dest, alias.parent), target_is_directory=True
                    )
                    rollback.callback(alias.unlink)
                if (
                    alias.resolve() != dest
                    or snapshot(dest)[0] != old[dest.name]["sha256"]
                ):
                    raise ValueError("Activation drift")
            os.replace(next_lock, lock)
            rollback.pop_all()
    return names
