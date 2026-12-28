"""Read-only skill discovery and explicit, pinned project installation."""

import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.parse
import urllib.request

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
    found = {}
    for root in roots:
        for path in sorted(root.glob("*/SKILL.md")):
            name = path.parent.name
            if SLUG.fullmatch(name):
                found.setdefault(name, path.parent)
    return found


def search(term, home, online=False):
    """Search only explicit terms. Never transmit the interview or install hits."""
    term = term.strip()
    if not re.fullmatch(r"[\w .+-]{2,64}", term):
        raise ValueError("Use a short public technology name")
    result = {"local": [n for n in inventory(home) if term.casefold() in n.casefold()]}
    if online:
        query = urllib.parse.urlencode({"q": term + " agent skills", "per_page": 10})
        req = urllib.request.Request(
            "https://api.github.com/search/repositories?" + query,
            headers={"User-Agent": "AgentC-discovery"},
        )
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
    return result


def safe_policy(root, home):
    path = home / ".config/agentc/approvals.json"
    if not path.exists():
        return {}
    if path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError("Approvals must be outside the project")
    return json.loads(path.read_text())


def entitled(rule, digest, resp):
    return (
        isinstance(rule, dict)
        and rule.get("sha256") == digest
        and rule.get("responsibility") == resp
        and rule.get("tested") is True
        and rule.get("risk") in ("low", "medium", "high")
        and (rule.get("risk") == "low" or rule.get("approved") is True)
        and bool(rule.get("license"))
        and bool(rule.get("source"))
        and bool(re.fullmatch(r"[a-f0-9]{40}", str(rule.get("commit", ""))))
    )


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
            digest, _ = snapshot(found[name])
        except (ValueError, OSError, yaml.YAMLError):
            return {"status": "invalid-package"}
        ok = entitled(policy.get(name), digest, entry["responsibility"])
        return {"sha256": digest, "status": "eligible" if ok else "needs-review"}

    for i, entry in enumerate(plan["proposals"]):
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
            alternate_checks.append({"id": other["id"], **check})
        matches.append(
            {"id": entry["id"], "responsibility": entry["responsibility"], **result}
        )
    gaps = {}
    for cat in plan["gaps"]:
        if not isinstance(cat, str):
            raise TypeError("Invalid category")
        terms = {cat.casefold(), *cat.casefold().split("-")}
        gaps[cat] = [n for n in found if any(t in n for t in terms if len(t) > 2)]
    for r in matches:
        if r["status"] == "not-found":
            gaps.setdefault(r["id"], [])
    return {
        "matches": matches,
        "alternatives": alternate_checks,
        "local_gap_candidates": gaps,
        "requests": [
            {"category": k, "query": f"{k} agent skill SKILL.md", "local": v}
            for k, v in gaps.items()
        ],
    }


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
    scores = []
    for name, cases in variants.items():
        if set(cases) != set(control):
            raise ValueError("All variants need identical case IDs")
        for case in cases.values():
            if (
                type(case["passed"]) != bool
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


def install(plan, root, home, names):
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
        digest, files = snapshot(found[name])
        rule = policy.get(name)
        if not entitled(rule, digest, item["responsibility"]):
            raise ValueError(f"Missing approval or changed package: {name}")
        rule = {
            k: rule[k]
            for k in ("source", "commit", "license", "sha256", "responsibility", "risk")
        }
        if any(
            r["responsibility"] == item["responsibility"] and k != name
            for k, r in old.items()
        ):
            raise ValueError("Responsibility already installed")
        dest = root / ".agents/skills" / name
        alias = root / ".claude/skills" / name
        check_path(root, dest)
        check_path(root, alias.parent)
        if dest.exists() or alias.is_symlink() or alias.exists() or name in old:
            if (
                alias.is_symlink()
                and alias.resolve() == dest
                and dest.is_dir()
                and snapshot(dest)[0] == digest
                and old.get(name) == rule
            ):
                continue
            raise ValueError(f"Existing installation differs: {name}")
        pending.append((dest, alias, files))
        old[name] = rule
    if not pending:
        return names
    lock.parent.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        for dest, alias, files in pending:
            dest.mkdir(parents=True)
            created.append(dest)
            for rel, data in files.items():
                file = dest / rel
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_bytes(data)
            alias.parent.mkdir(parents=True, exist_ok=True)
            alias.symlink_to(
                os.path.relpath(dest, alias.parent), target_is_directory=True
            )
            created.append(alias)
        with tempfile.NamedTemporaryFile(dir=lock.parent, delete=False, mode="w") as f:
            json.dump(old, f, ensure_ascii=False, indent=2)
        os.replace(f.name, lock)
    except Exception:
        for path in reversed(created):
            if path.is_symlink():
                path.unlink()
            else:
                shutil.rmtree(path)
        raise
    return names
