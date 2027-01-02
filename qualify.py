"""Local installation + discovery rehearsal. A hold report cannot authorize release."""

import argparse
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from setup_agentc import ROOT, optional_tools, package

import evidence

VERSION = "v1.0.0-rc.1"
GIT = ["/usr/bin/git", "--no-replace-objects", "-c", "core.fsmonitor=false",
       "-c", "core.hooksPath=/dev/null"]
GIT_ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}


def inventory(files):
    """Reproducible distribution inventory. External prerequisites are not bundled."""
    components = [
        ("AgentC", VERSION, "Apache-2.0", "bundled"),
        ("Python", ">=3.10", "PSF-2.0", "runtime"),
        ("PyYAML", "6.x", "MIT", "runtime"),
        ("cryptography", ">=41", "Apache-2.0 OR BSD-3-Clause", "evidence"),
        ("Node.js", ">=22.15", "MIT AND third-party notices", "gallery"),
        ("mermaid", "11.17.2", "MIT", "gallery"),
        ("playwright-core", "1.61.1", "Apache-2.0", "gallery"),
        ("Chromium", "system", "BSD-3-Clause AND third-party notices", "gallery"),
        ("Git", "system", "GPL-2.0-only", "coordinator"),
        ("libseccomp", "system", "LGPL-2.1-only", "isolation"),
        ("bubblewrap", "system", "LGPL-2.1-or-later", "optional isolation"),
    ]
    import yaml
    for name, raw in sorted(files.items()):
        if name.startswith("packs/") and name.endswith("/manifest.yaml"):
            pack = yaml.safe_load(raw)
            components.append((pack["id"], pack["version"], pack["license"], "bundled pack"))
    return {
        "version": VERSION,
        "license_review": "pending",
        "components": [dict(name=n, version=v, license=l, scope=s) for n,v,l,s in components],
        "files": {n: hashlib.sha256(data).hexdigest() for n,data in sorted(files.items())},
    }



def build():
    _, files = package(["codex", "claude"])
    def include(name):
        path = ROOT / name
        if path.resolve() != path or not path.is_file():
            raise ValueError("Missing or linked release resource")
        files[name] = path.read_bytes()

    include("setup_agentc.py")
    include("agentc")
    include("evidence.py")
    include("docs/qualification.md")
    include("docs/license-review.md")
    include("docs/journey-validation.md")
    include("docs/pilots.md")
    include("docs/benchmark-cases.json")
    for entry in ("server.py", "index.html", "README.md", "test_server.py", "check_browser.py"):
        include("examples/clinic-pilot/" + entry)
    for entry in ("README.md", "bookings.py", "legacy.py", "exam.py", "exam.html", "sw.js"):
        include("examples/pilots/" + entry)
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
    files["inventory.json"] = evidence.canonical(inventory(files))
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for name, raw in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = (0o100755 if name == "agentc" else 0o100644) << 16
            z.writestr(info, raw, compress_type=ZIP_DEFLATED)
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
            [*GIT, *args], env=GIT_ENV, cwd=repository, timeout=15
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
    "subscription-benchmark": ("measured", "matched", "independent", "advance", "skill-comparison", "20-runs"),
    "live-host-validation": ("codex", "claude", "gallery", "resume", "upgrade", "bounded", "isolated", "failover"),
    "disposable-github-and-release": (
        "new", "existing", "scope-change", "github", "test-deploy",
        "interrupt", "restore", "handover", "mobile", "five-gates", "monitoring",
        "rollback", "owner-approval", "regression-suite",
    ),
    "license-review": ("apache-2.0", "dependencies", "support", "rollback"),
    "protected-self-update": (
        "branch", "review", "five-gates", "self-approval-denied", "policy-protected", "rollback",
    ),
}


# One signed group for each acceptance case, including regression coverage.
TASKS = {
    "subscription-benchmark": [22, *range(80, 85)],
    "live-host-validation": [*range(1, 22), *range(23, 44), *range(85, 89)],
    "disposable-github-and-release": [*range(44, 80), 89],
    "license-review": [91],
    "protected-self-update": [90],
}
TASKS = {key: [f"T{i:02d}" for i in ids] for key, ids in TASKS.items()}


def profile_requirements(profile):
    if profile == "original":
        return REQUIREMENTS, TASKS
    if profile != "available-hosts":
        raise ValueError("Unknown qualification profile")
    checks = dict(REQUIREMENTS)
    checks["live-host-validation"] = (
        "codex", "agy", "gallery", "resume", "upgrade", "supervised", "isolated", "failover")
    checks["subscription-benchmark"] = (
        "measured", "matched", "independent", "agy", "gemini-4-neon-low", "skill-comparison", "20-runs")
    checks["disposable-github-and-release"] += ("clinic", "exam", "sqlite-restore")
    tasks = {k: [task for task in v if task not in ("T39", "T81")] for k, v in TASKS.items()}
    tasks["live-host-validation"].append("AGY-01")
    tasks["subscription-benchmark"].append("AGY-BASELINE")
    return checks, tasks


def pending(archive, lookup, requirements=REQUIREMENTS):
    """Read only authenticated coordinator receipts from outside the package."""
    digest = hashlib.sha256(archive).hexdigest()
    with ZipFile(io.BytesIO(archive)) as z:
        names = set(z.namelist())
    missing = []
    for key, checks in requirements.items():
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
        previous = base / "previous"
        with ZipFile(io.BytesIO(archive)) as z:
            z.extractall(factory)
            z.extractall(previous)
        # A distinct synthetic snapshot exercises the pointer switch on upgrade.
        with (previous / "skills/agentc/SKILL.md").open("ab") as skill:
            skill.write(b"\n<!-- previous rehearsal snapshot -->\n")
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
            settings = project / "user-settings.json"
            settings.write_text('{"locale":"ar"}')
            invoke(previous / "setup_agentc.py", "install", "--apply")
            aliases = [project / host / "skills/agentc" for host in (".agents", ".claude")]
            old = aliases[0].resolve(strict=True)
            invoke(setup, "upgrade", "--apply")
            if (not invoke(setup, "doctor")["matches_source"]
                    or aliases[0].resolve(strict=True) == old or not aliases[0].samefile(aliases[1])):
                raise ValueError("Upgrade did not switch both host aliases")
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
            invoke(setup, "doctor")
            invoke(setup, "uninstall", "--apply")
            if settings.read_text() != '{"locale":"ar"}':
                raise ValueError("Lost user settings")
            if manifest.exists() != (mode == "existing") or (
                manifest.exists() and manifest.read_text() != original
            ):
                raise ValueError("Unexpected project changes")
        if build() != archive:
            raise ValueError("Protected sources changed")
    # Legacy coordinator callbacks may narrow evidence, never substitute unsigned rows.
    if lookup:
        digest = hashlib.sha256(archive).hexdigest()
        commit = revision()
        rows = {}
        if commit:
            try:
                rows = evidence.Registry(ROOT, digest, commit, REQUIREMENTS, TASKS).read()
            except (OSError, ValueError, TypeError, KeyError, ImportError, sqlite3.Error):
                pass
        def corroborate(pin, group):
            row = rows.get(group)
            return row if row and row == lookup(pin, group) else None
        remaining = pending(archive, corroborate)
    else:
        remaining = pending(archive, None)
    return archive, {
        "projects": modes,
        "repeatable": True,
        "protected_sources_unchanged": True,
        "digest": hashlib.sha256(archive).hexdigest(),
        "decision": "hold" if remaining else "ready-for-review",
        "pending": remaining,
    }



def revision():
    """An extracted distribution can rehearse but cannot attest a source commit."""
    if not (ROOT / ".git").exists():
        return None
    try:
        def git(*args):
            return subprocess.check_output(
                [*GIT, *args], env=GIT_ENV, cwd=ROOT, timeout=15,
                stderr=subprocess.DEVNULL, text=True,
            ).strip()
        head = git("rev-parse", "--verify", "HEAD")
        if git("status", "--porcelain", "--untracked-files=all"):
            return None
        return head
    except (OSError, subprocess.SubprocessError):
        return None


def report(command, args):
    profile = getattr(args, "profile", "original")
    requirements, tasks = profile_requirements(profile)
    commit = revision()
    if args.output and args.output.resolve().is_relative_to(ROOT):
        raise ValueError("Keep archives outside the checkout")
    if command == "qualify":
        archive, result = rehearse()
    else:
        archive = build()
        result = {"digest": hashlib.sha256(archive).hexdigest()}
    if revision() != commit:
        raise ValueError("Checkout changed")
    digest = result["digest"]
    receipts = {}
    registry = "unbound"
    if args.record and not commit:
        raise ValueError("Require clean checkout")
    if commit:
        try:
            ledger = evidence.Registry(ROOT, digest, commit, requirements, tasks, profile=profile)
            if args.record:
                result["recorded"] = ledger.record(*(p.read_bytes() for p in args.record))
            receipts = ledger.read()
            registry = "verified" if receipts else "empty"
        except FileNotFoundError:
            if args.record:
                raise
            registry = "missing"
        except (OSError, ValueError, TypeError, KeyError, ImportError, sqlite3.Error):
            if args.record:
                raise
            registry = "invalid"
    remaining = pending(archive, lambda _, group: receipts.get(group), requirements)
    if not commit:
        remaining.append("clean-source-revision")
    if not remaining and command != "qualify":
        checked, _ = rehearse()
        if checked != archive or revision() != commit:
            raise ValueError("Source changed during qualification")
    ready = "READY-FOR-REVIEW" if profile == "original" else "SUPERVISED-REVIEW"
    result.update(version=VERSION, commit=commit, registry=registry, pending=remaining,
                  profile=profile, decision="HOLD" if remaining else ready,
                  excluded_tasks=[] if profile == "original" else ["T39", "T81"],
                  verified_tasks=sorted(t for row in receipts.values() for t in row["tasks"]),
                  evidence={k: {name: row[name] for name in
                                ("author", "reviewer", "tested_at", "report_sha256")}
                            for k, row in receipts.items()})
    if command == "doctor":
        import host_cli
        import yaml
        import shutil
        result["hosts"] = host_cli.status()
        result["runtime"] = {"python": sys.version.split()[0], "platform": sys.platform,
                             "pyyaml": yaml.__version__, "git": bool(shutil.which("git")),
                             "gh": bool(shutil.which("gh")), "gallery": optional_tools()}
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
        name = args.output / f"AgentC-{VERSION}.zip"
        with name.open("xb") as stream:
            stream.write(archive)
        if hashlib.sha256(name.read_bytes()).hexdigest() != digest:
            raise ValueError("Archive write failed")
        result["archive"] = str(name)
    return result


def next_steps(result):
    """Plain-language actions for the doctor report, most useful first."""
    steps = []
    hosts = result.get("hosts", {})
    installed = [n for n, h in hosts.get("hosts", {}).items() if h.get("installed")]
    if not installed:
        steps.append("ثبّت وكيلاً واحداً على الأقل، مثل Claude Code أو Codex، قبل التنفيذ الفعلي. "
                     "المقابلة والتخطيط يعملان بدونه.")
    if hosts.get("ambiguous_billing"):
        steps.append("توجد مفاتيح API أو عناوين مزوّدين في بيئتك، فقد تُحسب التكلفة خارج اشتراكك. "
                     "شغّل الفحص بعزل عبر ./agentc --clean-billing hosts status.")
    if hosts.get("reason") == "missing_enforcement":
        steps.append("التنفيذ الحي متوقف حتى تعتمد خطة وتُفعَّل ضوابط العزل. "
                     "للتجربة دون اشتراك استخدم مثال غرفة التحكم في Studio.")
    gallery = result.get("runtime", {}).get("gallery", {})
    if gallery and not all(gallery.values()):
        steps.append("أدوات رسم المخططات اختيارية. بدونها تبقى ملفات Mermaid قابلة للتعديل. "
                     "طريقة تثبيتها في README تحت «أدوات الرسم والاختبار».")
    if result.get("decision") == "HOLD":
        steps.append("كلمة HOLD تخص تأهيل الإصدار الرسمي فقط ولا تمنعك من التجربة.")
    return steps


def cli(argv):
    command = argv[0]
    parser = argparse.ArgumentParser(prog="agentc " + ("release status" if command == "release" else command))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--profile", choices=("original", "available-hosts"), default="original")
    parser.set_defaults(output=None, record=None)
    if command == "qualify":
        parser.add_argument("--output", type=Path)
        parser.add_argument("--record", nargs=2, type=Path, metavar=("ENVELOPE", "REPORT"))
    args = parser.parse_args(argv[2:] if command == "release" else argv[1:])
    try:
        result = report(command, args)
    except (OSError, ValueError, TypeError, KeyError, ImportError, sqlite3.Error, subprocess.SubprocessError):
        message = "تعذّر التحقق من الحزمة أو تسجيل الدليل. راجع النسخة والصلاحيات والتوقيع والتكرار ومسار الإخراج."
        print(json.dumps(dict(decision="HOLD", error=message), ensure_ascii=False) if args.json else message)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"تأهيل {VERSION} • {args.profile} • {result['decision']}")
        print("بصمة الحزمة", result["digest"])
        print("نسخة المصدر", result["commit"] or "غير مثبّتة")
        print("سجل الأدلة", result["registry"])
        print("المهام المشمولة بأدلة الإصدار", len(result["verified_tasks"]), "/ 91")
        for group in result["pending"]:
            print("بانتظار", group)
        if command == "doctor":
            from broker import _arabic
            print("بيئة التشغيل", _arabic(result["runtime"]))
            print(_arabic(result["hosts"]).strip())
            steps = next_steps(result)
            if steps:
                print("\nالخطوات التالية")
                for n, step in enumerate(steps, 1):
                    print(f"{n}. {step}")
        if args.output:
            print("الأرشيف المحلي", result["archive"])
    # Diagnostic queries succeed on HOLD. Qualification is a blocking gate.
    return int(command == "qualify" and bool(result["pending"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    target = parser.parse_args().output
    artifact, result = rehearse()
    target.mkdir(parents=True, exist_ok=True)
    with (target / "agentc.zip").open("xb") as f:
        f.write(artifact)
    print(json.dumps(result))
