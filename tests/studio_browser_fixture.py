"""Synthetic operator, guard and reviewer for the installed Studio browser journey."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

home = Path.home()
root = Path.cwd()
if root != home / "project" or not home.name.startswith("agentc-installed-"):
    raise SystemExit("Run from studio/installed.test.cjs in a disposable HOME")
sys.path.insert(0, str(root / ".agents/skills/agentc/scripts"))

import host_cli
import planning
import quality
import runtime
from design_gate import DecisionStore
from policy import Policy
from studio_api import Workspace
from test_guard import BACKEND
from test_quality_provider import Provider
from test_subscription_runner import install_hosts

key = "guided-task" if sys.argv[2:] == ["guided"] else "F-build"


def plan():
    backlog = planning.schedule(
        {
            "name": "sample",
            "constraints": "offline",
            "features": [
                {
                    "id": "F",
                    "title": "edit",
                    "allowed_paths": ["x"],
                    "acceptance": "change x",
                }
            ],
        }
    )
    backlog["tasks"][1].update(token_ceiling=40, id=key)
    return runtime.from_backlog(
        backlog,
        plan_id="draft",
        budget=40,
        parallel=1,
        views={"overview": "v1"},
        attempts={key: [{"worker": "codex", "cost": 16, "review_cost": 4}]},
    )


def authorize(gate, output):
    assert output["reason"] == "host approval required"
    gate.configure("studio", "1")
    design = DecisionStore(gate)
    design.review("dev", "reviewer", "overview", "v1", "proof", "options", "verified")
    design.decide("studio", "overview", "v1", "approve")
    contract = {
        "developer": "dev",
        "evaluator": "external",
        "workflow": "pilot",
        "risks": [],
        "exemptions": {},
        "platform": "cli",
        "preview": False,
        "requirements": {"F": "change x"},
        "cases": [{"requirement": "F", "data": "private", "expected": [201, 409]}],
    }
    manifest = plan()
    manifest["id"] = output["plan"]
    manifest["tasks"][0]["acceptance_pin"] = quality.seal(
        gate, contract, "broken", "reference", Provider()
    )["acceptance"]
    if key == "F-build":
        install_coordinator(gate)
    path = gate.vault / f"studio-{key}.json"
    path.write_text(json.dumps(manifest))
    path.chmod(0o600)


def install_coordinator(gate):
    guard = home / "synthetic-guard"
    guard.write_text(BACKEND)
    guard.chmod(0o700)
    config = {
        "hosts": {k: asdict(v) for k, v in install_hosts(home).items()},
        "guard": {"executable": guard, "sha256": runtime.digest(guard.read_bytes())},
    }
    path = gate.vault / "hosts.json"
    path.write_text(json.dumps(config, default=str))
    path.chmod(0o600)


def main(action):
    if action == "draft":
        node = {
            "id": key,
            "kind": "agent",
            "prompt": plan()["tasks"][0]["objective"],
            "host": "codex",
            "paths": ["x"],
            "tokens": 40,
        }
        return {
            "goal": "Review an offline change",
            "studio": {"workflow": {"nodes": [node], "edges": [], "budget": 40}},
        }
    gate = Policy(home / ".config/agentc/coordinator", root)
    if action == "setup":
        install_coordinator(gate)
        return plan()["tasks"][0]["objective"]
    run = Workspace(root, home).request("run.status", {})
    output = run["states"][key]["output"]
    if action == "approve":
        authorize(gate, output)
    manifest = json.loads((gate.vault / f"studio-{key}.json").read_text())
    _, revision = runtime.revision_for(root, manifest)
    broker = host_cli.configured(gate, root, "studio", manifest, revision)
    if action == "approve":
        broker.approve()
    elif action == "review":
        assert output["reason"] == "review" and "+after" in output["patch"]
        (lease,) = broker.status()["reservations"]
        broker.reviewed(lease["id"], "passed", 2, patch_sha256=output["sha256"])


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1])))
