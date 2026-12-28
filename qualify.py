"""Local installation + discovery rehearsal. A hold report cannot authorize release."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from setup_agentc import ROOT, package


def build():
    _, files = package(["codex", "claude"])
    files["setup_agentc.py"] = (ROOT / "setup_agentc.py").read_bytes()
    for doc in [
        "setup",
        "quality",
        "delivery",
        "benchmark",
        "tracker",
        "subscriptions",
    ]:
        p = ROOT / "docs" / (doc + ".md")
        if p.exists():
            files["docs/" + p.name] = p.read_bytes()
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for name, raw in sorted(files.items()):
            z.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def rehearse():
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
    return archive, {
        "projects": modes,
        "repeatable": True,
        "protected_sources_unchanged": True,
        "digest": hashlib.sha256(archive).hexdigest(),
        "decision": "hold",
        "pending": [
            "subscription-benchmark",
            "live-host-validation",
            "disposable-github-and-release",
            "license-review",
            "protected-self-update",
        ],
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
