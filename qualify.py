"""Local installation + discovery rehearsal. A hold report cannot authorize release."""

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from setup_agentc import ROOT, package


def build():
    _, files = package(["codex", "claude"])
    def include(name):
        path = ROOT / name
        if path.resolve() != path or not path.is_file():
            raise ValueError("Missing or linked release resource")
        files[name] = path.read_bytes()

    include("setup_agentc.py")
    for name in ("CHANGELOG.md", "CONTRIBUTING.md", "README.md",
                 "examples/clinic.json", "examples/clinic-roadmap.json",
                 "packs/README.md", "catalog.html", "docs/architecture/index.html",
                 "docs/specs/README.md", "qualify.py"):
        if (ROOT / name).is_file():
            include(name)
    for doc in [
        "setup",
        "phase2",
        "coverage",
        "runtime",
        "quality",
        "delivery",
        "operations",
        "recovery",
        "monitoring",
        "benchmark",
        "tracker",
        "subscriptions",
        "guard",
        "handoff",
    ]:
        p = ROOT / "docs" / (doc + ".md")
        if p.exists():
            include("docs/" + p.name)
    for number in range(1, 15):
        include(f"docs/specs/AC-{number:02d}.md")
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for name, raw in sorted(files.items()):
            z.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def self_update(repository, branch, revision, *, author, owner, evaluate, review):
    """Check a pinned AgentC skill change with the installed coordinator.

    evaluate and review are authenticated independent host operations. A receipt
    is for this revision alone. No code is loaded from the candidate checkout.
    """
    if (
        not re.fullmatch(r"(feat|fix|docs|chore|refactor|test)/[A-Za-z][A-Za-z0-9_-]*", branch)
        or set(revision) != {"base", "head", "candidate", "acceptance", "policy"}
        or not all(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", revision[k])
                   for k in ("head", "base", "candidate"))
        or not re.fullmatch("[0-9a-f]{64}", revision["acceptance"])
        or not revision["policy"].strip()
        or not all(isinstance(v, str) and v and v.strip() == v for v in (author, owner))
    ):
        raise ValueError("Invalid self-development request")
    revision = revision.copy()
    base, head, candidate = (revision[k] for k in ("base", "head", "candidate"))

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", *args], cwd=repository, timeout=15
        ).decode()

    def current():
        for name, expected in (("staging", base), (branch, head)):
            if git("rev-parse", "--verify", "refs/heads/" + name).strip() != expected:
                raise ValueError("Review the updated branch tips")

    current()
    if git("merge-base", base, head).strip() != base or head == base:
        raise ValueError("Branch must include current staging changes")
    if candidate != head and (
        git("show", "-s", "--format=%P", candidate).strip() != base + " " + head
        or git("rev-parse", candidate + "^{tree}") != git("rev-parse", head + "^{tree}")
    ):
        raise ValueError("Unreviewed candidate tree or parents")
    files = git(
        "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", base, head, "--"
    ).split("\x00")[:-1]
    if not files:
        raise ValueError("No self-development changes")
    sensitive = False
    for name in files:
        if name.startswith("docs/") and name.endswith(".md"):
            pass
        elif (
            re.fullmatch(r"skills/[a-z0-9_-]+/(SKILL|references/[a-zA-Z0-9_-]+)\.md", name)
            or re.fullmatch(r"packs/[a-z0-9_-]+/manifest\.yaml", name)
        ):
            sensitive = True
        else:
            raise PermissionError("Policy, evaluator and core changes require separate review")
        entry = git("ls-tree", head, "--", name)
        if not entry.startswith("100644 blob "):
            raise PermissionError("Only regular files may be added or updated")
    result = evaluate(revision.copy())
    if (
        result.get("mode") != "verified"
        or result.get("revision") != revision
        or result.get("merge_allowed") is not True
        or result.get("gates") != dict.fromkeys(
            ("code", "tests", "security", "acceptance", "product"), "passed"
        )
    ):
        raise PermissionError("Independent gate evidence missing or stale")
    decision = review(revision.copy(), tuple(files), sensitive)
    reviewer = decision.get("reviewer") if decision else None
    if (
        not isinstance(reviewer, str) or not reviewer or reviewer != reviewer.strip()
        or reviewer.casefold() == author.casefold()
        or sensitive and reviewer != owner
        or decision.get("revision") != revision
        or decision.get("verdict") != "approved"
    ):
        raise PermissionError("Independent review required for this revision")
    current()
    return dict(branch=branch, revision=revision, files=files, sensitive=sensitive,
                author=author, reviewer=reviewer, gates=result["gates"].copy())


REQUIREMENTS = {
    "subscription-benchmark": ("measured", "matched", "independent", "advance"),
    "live-host-validation": ("codex", "claude", "gallery", "resume", "upgrade"),
    "disposable-github-and-release": (
        "new", "existing", "scope-change", "github", "test-deploy",
        "interrupt", "restore", "handover",
    ),
    "license-review": ("apache-2.0", "dependencies", "support", "rollback"),
    "protected-self-update": (
        "branch", "review", "five-gates", "self-approval-denied", "policy-protected",
    ),
}


def pending(archive, lookup):
    """Read only authenticated coordinator receipts from outside the package."""
    digest = hashlib.sha256(archive).hexdigest()
    with ZipFile(io.BytesIO(archive)) as z:
        names = set(z.namelist())
    missing = []
    for key, checks in REQUIREMENTS.items():
        receipt = lookup(digest, key) if lookup else None
        if (
            not isinstance(receipt, dict) or receipt.get("digest") != digest
            or receipt.get("requirement") != key
            or any(not isinstance(receipt.get(role), str)
                   or not receipt[role] or receipt[role] != receipt[role].strip()
                   for role in ("author", "reviewer"))
            or receipt["reviewer"].casefold() == receipt["author"].casefold()
            or not isinstance(receipt.get("checks"), dict)
            or not all(receipt.get("checks", {}).get(c) is True for c in checks)
        ):
            missing.append(key)
    if not {"LICENSE", "CHANGELOG.md", "CONTRIBUTING.md", "docs/setup.md"} <= names:
        missing.append("distribution-docs")
    return missing


def rehearse(lookup=None):
    archive = build()
    if build() != archive:
        raise ValueError("Package changed during rehearsal")
    modes = ["new", "existing"]
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        factory = base / "factory"
        with ZipFile(io.BytesIO(archive)) as z:
            z.extractall(factory)
        env = {"HOME": tmp, "PATH": "", "PYTHONDONTWRITEBYTECODE": "1"}
        for mode in modes:
            project = base / mode
            project.mkdir()
            manifest = project / "package.json"
            original = '{"dependencies":{"react":"18"}}'
            if mode == "existing":
                manifest.write_text(original)

            def invoke(entry, *args, project=project):
                return json.loads(
                    subprocess.check_output(
                        [
                            sys.executable,
                            "-B",
                            str(entry),
                            "--project",
                            str(project),
                            *args,
                        ],
                        env=env,
                        cwd=project,
                    )
                )

            setup = factory / "setup_agentc.py"
            invoke(setup, "install", "--apply")
            invoke(setup, "doctor")
            brief = json.loads((ROOT / "examples/clinic.json").read_text())
            brief.update(mode=mode, preserve="Booking receipts", diagrams="context")
            change = json.loads((ROOT / "examples/clinic-roadmap.json").read_text())
            change["diagrams"] = "context,state"
            for host, answers in [(".agents", brief), (".claude", change)]:
                path = base / "answers.json"
                path.write_text(json.dumps(answers))
                plan = invoke(
                    project / host / "skills/agentc/scripts/agentc.py",
                    "--input",
                    str(path),
                    "--plan",
                )
                out = Path(plan["revision"])
                if not (out / "diagrams/context.mmd").is_file():
                    raise ValueError("Missing context")
            if (
                not (out / "impact.json").is_file()
                or len(plan["phase2"]["backlog"]["tasks"]) != 12
            ):
                raise ValueError("Missing scope change or work items")
            if mode == "existing" and not plan["observed"]["evidence"]:
                raise ValueError("Missing adoption evidence")
            invoke(setup, "uninstall", "--apply")
            if manifest.exists() != (mode == "existing") or (
                manifest.exists() and manifest.read_text() != original
            ):
                raise ValueError("Unexpected project changes")
        if build() != archive:
            raise ValueError("Protected sources changed")
    remaining = pending(archive, lookup)
    return archive, {
        "projects": modes,
        "repeatable": True,
        "protected_sources_unchanged": True,
        "digest": hashlib.sha256(archive).hexdigest(),
        "decision": "hold" if remaining else "ready-for-review",
        "pending": remaining,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    target = parser.parse_args().output
    artifact, result = rehearse()
    target.mkdir(parents=True, exist_ok=True)
    with (target / "agentc.zip").open("xb") as f:
        f.write(artifact)
    print(json.dumps(result))
