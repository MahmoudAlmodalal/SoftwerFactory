import hashlib
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))

import studio_permissions
import studio_run


class StudioRun(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.root = self.home / "project"
        self.root.mkdir()

    def call(self, action, **data):
        return studio_run.request(self.root, self.home, "run." + action, data)

    def test_no_execution_from_a_client_supplied_workflow(self):
        with self.assertRaises(ValueError):
            self.call("start", graph={"nodes": [{"kind": "approval", "id": "A"}]})
        self.assertEqual(self.call("status"), {})

    def test_agent_requires_operator_manifest_for_exact_prompt_and_limit(self):
        node = {
            "kind": "agent",
            "id": "draft",
            "host": "codex",
            "model": "example",
            "tokens": 50,
            "prompt": "Write the changelog",
            "paths": ["CHANGELOG.md"],
            "skills": ["notes"],
        }
        context = {
            "run": "synthetic",
            "attempt": 1,
            "messages": ["Include tests"],
            "revision": "v1",
        }
        result = studio_run.execute(self.root, self.home, node, context)
        self.assertEqual(result["status"], "pending")
        scope = result["output"]
        self.assertEqual(scope["objective"], "Write the changelog\nInclude tests")
        self.assertEqual(scope["manifest"], "studio-draft.json")
        self.assertEqual(scope["skills"], ["notes"])
        self.assertEqual(scope["actor"], "studio")
        self.assertEqual(scope["contextRevision"], "v1")
        self.assertEqual(scope["tokens"], 50)
        self.assertEqual(result["used"], 0)

    def test_retry_requires_the_named_alternative_and_original_scope(self):
        node = {
            "kind": "agent",
            "id": "draft",
            "host": "codex",
            "model": "example",
            "tokens": 50,
            "prompt": "Write the changelog",
            "paths": ["CHANGELOG.md"],
            "attempts": 2,
            "alternatives": [
                {"host": "claude", "model": "sandbox", "paths": ["unapproved"]}
            ],
        }
        context = {"run": "synthetic", "attempt": 2, "messages": []}
        result = studio_run.execute(self.root, self.home, node, context)
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["output"]["host"], "claude")
        self.assertEqual(result["output"]["paths"], ["CHANGELOG.md"])
        self.assertEqual(result["output"]["model"], "sandbox")

    def test_only_verified_patch_is_exposed_without_private_review_notes(self):
        folder = self.home / "runtime-demo"
        folder.mkdir()
        patch = b"--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n"
        (folder / "write-1.patch").write_bytes(patch)
        sha = hashlib.sha256(patch).hexdigest()
        (folder / "state.json").write_text(
            json.dumps(
                {
                    "head": "1" * 40,
                    "revision": "2" * 64,
                    "notes": "PRIVATE",
                    "tasks": {
                        "write": {"history": [{"job": "write-1", "sha256": sha}]}
                    },
                }
            )
        )
        proposal = studio_run.proposal(self.home, "demo", "write", "2" * 64, sha)
        self.assertEqual(proposal["patch"], patch.decode())
        self.assertEqual(proposal["head"], "1" * 40)
        self.assertEqual(proposal["sha256"], sha)
        self.assertNotIn("PRIVATE", json.dumps(proposal))
        (folder / "write-1.patch").write_text("new content")
        with self.assertRaises(ValueError):
            studio_run.proposal(self.home, "demo", "write", "2" * 64, sha)

    def preview(self, nodes, edges=(), checks=None, **settings):
        import studio_simulation

        graph = dict(nodes=nodes, edges=list(edges), **settings)
        doc = {"goal": "Review a synthetic draft", "studio": {"workflow": graph}}
        if checks is not None:
            doc["studio"]["checks"] = checks
        answers = self.root / ".agentc/discovery/answers.json"
        answers.parent.mkdir(parents=True, exist_ok=True)
        answers.write_text(json.dumps(doc))
        return studio_simulation.preview(self.root, self.home, doc)["simulation"]

    def approve(self, approval):
        studio_permissions.request(
            self.root,
            self.home,
            "permission.approve",
            {"id": approval, "duration": "once"},
        )

    def start(self, nodes, edges=(), **settings):
        token = self.preview(nodes, edges, **settings)
        studio_permissions.request(
            self.root, self.home, "permission.policy", {"rules": {"*": "auto"}}
        )
        return self.call("start", simulation=token)

    def settled(self):
        for _ in range(300):
            run = self.call("status")
            if run["status"] != "running":
                return run
            time.sleep(0.02)
        self.fail("Run did not settle")

    def test_parallel_workers_feed_only_their_successors_and_follow_condition(self):
        def code(name, content):
            return {
                "id": name,
                "kind": "code",
                "language": "python",
                "code": "output=" + content,
            }

        start = self.start(
            [
                code("left", "1"),
                code("right", "2"),
                code("join", "inputs['left'] + inputs['right']"),
                {
                    "id": "test",
                    "kind": "condition",
                    "when": {"field": "join", "value": 3},
                },
                {"id": "skip", "kind": "approval"},
            ],
            [
                {"source": "left", "target": "join"},
                {"source": "right", "target": "join"},
                {"source": "join", "target": "test"},
                {"source": "test", "target": "skip", "on": "no"},
            ],
            parallel=2,
        )
        self.assertEqual(start["status"], "running")
        self.assertEqual(
            {k for k, row in start["states"].items() if row["status"] == "running"},
            {"left", "right"},
        )
        done = self.settled()
        self.assertEqual(done["status"], "success")
        self.assertEqual(done["states"]["join"]["output"], 3)
        self.assertEqual(done["states"]["skip"]["status"], "skipped")

    def test_guarded_work_reserves_before_dispatch_and_waits_without_a_manifest(self):
        node = {
            "id": "build",
            "kind": "agent",
            "prompt": "Write tests",
            "host": "codex",
            "model": "example",
            "paths": ["tests.py"],
            "tokens": 100,
        }
        started = self.start([node], budget=100)
        self.assertEqual(started["reserved"], 100)
        wait = self.settled()
        self.assertEqual(wait["status"], "waiting")
        self.assertEqual(
            wait["states"]["build"]["output"]["reason"], "host approval required"
        )
        self.assertEqual(wait["used"], 0)
        self.assertEqual(wait["reserved"], 0)
        fields = dict(id=wait["id"], revision=wait["revision"], node="build")
        report = self.call("authorization", **fields, manifest="outside", host="claude")
        self.assertEqual(report["code"], "missing_manifest")
        self.assertFalse(report["ready"])
        self.assertEqual(report["scope"]["manifest"], "studio-build.json")
        self.assertEqual(report["scope"]["host"], "codex")
        self.assertEqual(report["scope"]["objective"], "Write tests")
        self.assertEqual(self.call("status"), wait)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.call("authorization", **dict(fields, revision="old"))
        updated = self.call("message", id=wait["id"], targets=["build"], text="Changed")
        report = self.call("authorization", **dict(fields, revision=updated["revision"]))
        self.assertEqual(report, {"code": "scope_changed", "ready": False, "scope": {}})
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.call("resume", **fields)
        with self.assertRaises(ValueError):
            self.call(
                "decide",
                id=wait["id"],
                revision=wait["revision"],
                node="build",
                decision="approve",
            )

    def test_rejected_proposal_reports_only_its_fixed_reason(self):
        from unittest.mock import patch
        node = {"id": "build", "kind": "agent", "prompt": "Write tests",
                "host": "codex", "model": "example", "paths": ["tests.py"],
                "tokens": 100}
        report = {"state": "blocked", "tasks": {"build": {
            "state": "blocked", "used": 40, "attempt": 1, "rejected": "edit_not_found"}}}
        with patch.object(studio_run, "_route", lambda n, a: n), \
                patch.object(studio_run, "_store", lambda r, h: None), \
                patch.object(studio_run, "Policy", lambda *a: None), \
                patch.object(studio_run, "_scope", lambda n, c: {"plan": "p"}), \
                patch.object(studio_run, "_guarded", lambda *a, **k: ("ready", (None, None))), \
                patch.object(studio_run.host_cli, "_dispatch", lambda *a: report):
            result = studio_run.execute(self.root, self.home, node, {"attempt": 1})
        self.assertEqual(result["status"], "failure")
        self.assertEqual(result["output"], {"plan": "p", "reason": "blocked",
                                            "rejected": "edit_not_found"})

    def test_interrupted_worker_never_replays_without_reconciliation(self):
        token = self.preview(
            [
                {
                    "id": "slow",
                    "kind": "code",
                    "language": "python",
                    "code": "output=sum(range(5000000))",
                }
            ]
        )
        studio_permissions.request(
            self.root, self.home, "permission.policy", {"rules": {"*": "auto"}}
        )
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                """
import os, sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import studio_run
result = studio_run.request(Path(sys.argv[2]), Path(sys.argv[3]), "run.start",
                            {"simulation":sys.argv[4]})
os._exit(0 if result['status']=='running' else 1)
""",
                str(Path(studio_run.__file__).parent),
                str(self.root),
                str(self.home),
                token,
            ],
            check=True,
        )
        run = self.call("status")
        self.assertEqual(run["status"], "unknown")
        with self.assertRaises(ValueError):
            self.call("resume", id=run["id"])
        done = self.call(
            "decide",
            node="slow",
            id=run["id"],
            revision=run["revision"],
            decision="failure",
        )
        self.assertEqual(done["status"], "failure")
        self.assertEqual(done["states"]["slow"]["attempt"], 1)

    def test_pause_drains_inflight_work_and_stop_is_terminal(self):
        run = self.start(
            [
                {
                    "id": "slow",
                    "kind": "code",
                    "language": "python",
                    "code": "output=sum(range(5000000))",
                },
                {"id": "gate", "kind": "approval"},
            ],
            [{"source": "slow", "target": "gate"}],
        )
        key = run["id"]
        self.call("pause", id=key)
        for _ in range(200):
            paused = self.call("status")
            if paused["states"]["slow"]["status"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(
            paused["states"]["slow"]["status"], "success", paused["states"]
        )
        self.assertEqual(paused["states"]["gate"]["attempt"], 0)
        resumed = self.call("resume", id=key)
        self.assertEqual(resumed["states"]["gate"]["status"], "waiting")
        self.assertEqual(self.call("stop", id=key)["status"], "stopped")
        with self.assertRaises(ValueError):
            self.call("resume", id=key)

    def test_private_and_group_messages_reach_only_addressed_agents_at_next_boundary(
        self,
    ):
        agents = [
            {
                "kind": "agent",
                "id": name,
                "prompt": "Draft",
                "host": "codex",
                "model": "example",
                "tokens": 10,
                "paths": [name + ".md"],
            }
            for name in ("amy", "bo")
        ]
        run = self.start(
            [{"kind": "approval", "id": "plan"}, *agents],
            [{"source": "plan", "target": n["id"]} for n in agents],
            budget=20,
        )
        key = run["id"]
        self.call("message", id=key, targets=["amy"], text="Private")
        both = self.call("message", id=key, targets=["amy", "bo"], text="@bo Review")
        self.assertEqual(
            both["messages"][1]["delivery"], {"amy": "pending", "bo": "pending"}
        )
        self.assertEqual(both["messages"][1]["mentions"], ["bo"])
        with self.assertRaises(ValueError):
            self.call("message", id=key, targets=["amy"], text="@bo Don't forward")
        self.call(
            "decide", id=key, node="plan", revision=both["revision"], decision="approve"
        )
        state = self.settled()
        rows = state["states"]
        self.assertEqual(
            state["messages"][1]["delivery"], {"amy": "prepared", "bo": "prepared"}
        )
        self.assertEqual(
            rows["amy"]["output"]["objective"], "Draft\nPrivate\n@bo Review"
        )
        self.assertEqual(rows["bo"]["output"]["objective"], "Draft\n@bo Review")

    def test_identical_guidance_sent_during_a_job_stays_pending(self):
        from threading import Event
        from unittest.mock import patch

        entered, release = Event(), Event()

        def run_agent(*args):
            entered.set()
            release.wait(3)
            return {"status": "success", "used": 1, "output": {"reason": "passed"}}

        run = self.start(
            [
                {"kind": "approval", "id": "gate"},
                {
                    "kind": "agent",
                    "id": "dev",
                    "host": "codex",
                    "tokens": 10,
                    "prompt": "Build",
                    "paths": ["x"],
                },
            ],
            [{"source": "gate", "target": "dev"}],
            budget=10,
        )

        def send():
            return self.call("message", id=run["id"], targets=["dev"], text="Repeat")

        earlier = send()
        with patch("studio_run.execute", side_effect=run_agent):
            self.call(
                "decide",
                id=run["id"],
                node="gate",
                decision="approve",
                revision=earlier["revision"],
            )
            self.assertTrue(entered.wait(2))
            send()
            release.set()
            messages = self.settled()["messages"]
        self.assertEqual(
            [m["delivery"]["dev"] for m in messages], ["submitted", "pending"]
        )

    def test_check_failure_stops_following_work(self):
        (self.root / "bad.py").write_text("if")
        self.start(
            [
                {
                    "id": "verify",
                    "kind": "check",
                    "phase": "pre",
                    "check": "python-syntax",
                },
                {
                    "id": "other",
                    "kind": "code",
                    "language": "python",
                    "code": "output=42",
                },
            ],
            checks=[
                {
                    "id": "python-syntax",
                    "stage": "pre",
                    "required": True,
                    "runner": "local",
                }
            ],
        )
        run = self.settled()
        self.assertEqual(run["states"]["verify"]["output"]["status"], "failed")
        self.assertEqual(run["status"], "failure")
        self.assertEqual(run["states"]["other"]["attempt"], 0)

    def test_change_requires_current_pause_and_cannot_rewrite_completed_steps(self):
        nodes = [
            {
                "id": "ready",
                "kind": "condition",
                "when": {"field": "ok", "value": True},
            },
            {"id": "go", "kind": "approval", "title": "Original"},
        ]
        edges = [{"source": "ready", "target": "go"}]
        run = self.start(nodes, edges, facts={"ok": True})
        paused = self.call("pause", id=run["id"])
        nodes[1]["title"] = "Updated"
        token = self.preview(nodes, edges, facts={"ok": True})
        with self.assertRaises(ValueError):
            self.call(
                "change", id=run["id"], revision=run["revision"], simulation=token
            )
        changed = self.call(
            "change", id=run["id"], revision=paused["revision"], simulation=token
        )
        self.assertEqual(changed["status"], "paused")
        self.assertEqual(changed["graph"]["nodes"][1]["title"], "Updated")
        nodes[0]["when"]["value"] = False
        new = self.preview(nodes, edges, facts={"ok": True})
        with self.assertRaises(ValueError):
            self.call(
                "change", id=run["id"], revision=changed["revision"], simulation=new
            )
        resumed = self.call("resume", id=run["id"])
        self.assertEqual(resumed["graph"]["nodes"][0]["when"]["value"], True)
        self.assertEqual(resumed["states"]["ready"]["attempt"], 1)
        self.assertEqual(resumed["states"]["go"]["status"], "waiting")

    def test_change_of_head_invalidates_passed_checks_and_their_dependents(self):
        def git(*args):
            return subprocess.check_output(
                ["git", *args], cwd=self.root, text=True
            ).strip()

        def commit():
            git("add", "app.py")
            git(
                "-c",
                "user.email=ac@example.test",
                "-c",
                "user.name=Studio",
                "commit",
                "-qm",
                "test",
            )
            return git("rev-parse", "HEAD")

        git("init", "-q")
        app = self.root / "app.py"
        app.write_text("a=1")
        head = commit()
        app.write_text("invalid(")
        nodes = [
            {"id": "check", "kind": "check"},
            {"id": "decision", "kind": "approval"},
        ]
        edges = [{"source": "check", "target": "decision"}]
        checks = [
            {"id": "python-syntax", "required": True, "runner": "local", "stage": "pre"}
        ]
        run = self.start(nodes, edges, checks=checks)
        checked = self.settled()
        self.assertEqual(checked["states"]["check"]["output"]["sha"], head)
        self.assertEqual(checked["states"]["check"]["status"], "success")
        paused = self.call("pause", id=run["id"])
        commit()
        new = self.preview(nodes, edges, checks=checks)
        impact = self.call(
            "impact", id=run["id"], revision=paused["revision"], simulation=new
        )
        self.assertIn("check", impact["affected"])

    def test_review_gate_requires_separate_evidence_bound_to_the_attempt(self):
        from design_gate import DecisionStore
        from policy import Policy

        run = self.start([{"id": "review", "kind": "review"}])
        decision = {
            "id": run["id"],
            "revision": run["revision"],
            "node": "review",
            "decision": "approve",
        }
        with self.assertRaisesRegex(ValueError, "Independent"):
            self.call("decide", **decision, reviewer="somebody", evidence="forged")
        gate = run["states"]["review"]["review"]
        policy = Policy(self.home / ".config/agentc/coordinator", self.root)
        policy.configure("studio", "1")
        reviews = DecisionStore(policy)
        reviews.review(
            "studio",
            "independent",
            gate["id"],
            gate["revision"],
            "evidence",
            "alternatives",
            "verified",
        )
        reviews.decide("studio", gate["id"], gate["revision"], "approve")
        self.assertEqual(self.call("decide", **decision)["status"], "success")

    def test_failure_repair_returns_to_review_once_then_allows_independent_work(self):
        run = self.start(
            [
                {
                    "id": "build",
                    "kind": "code",
                    "language": "python",
                    "code": "output=1",
                    "attempts": 2,
                },
                {"id": "verify", "kind": "review", "attempts": 2},
                {
                    "id": "notify",
                    "kind": "code",
                    "language": "python",
                    "code": "output=2",
                },
            ],
            [
                {"source": "build", "target": "verify"},
                {"source": "verify", "target": "build", "on": "failure", "repair": 1},
            ],
            failure="continue",
        )
        gate = self.settled()
        self.call(
            "decide",
            id=run["id"],
            node="verify",
            revision=gate["revision"],
            decision="reject",
        )
        retry = self.settled()
        self.assertEqual(retry["states"]["build"]["attempt"], 2)
        done = self.call(
            "decide",
            id=run["id"],
            node="verify",
            revision=retry["revision"],
            decision="reject",
        )
        self.assertEqual(done["status"], "failure")
        self.assertEqual(done["states"]["notify"]["attempt"], 1)

    def test_workspace_requires_confirmation_of_the_full_impact_before_recheck(self):
        from studio_api import Workspace

        nodes = [
            {"id": "read", "kind": "code", "language": "python", "code": "output=1"},
            {
                "id": "verify",
                "kind": "condition",
                "when": {"field": "read", "value": 1},
            },
            {"id": "hold", "kind": "approval"},
        ]
        edges = [
            {"source": "read", "target": "verify"},
            {"source": "verify", "target": "hold"},
        ]
        self.start(nodes, edges)
        run = self.settled()
        workspace = Workspace(self.root, self.home)
        paused = workspace.request("run.pause", {"id": run["id"]})
        nodes[0]["code"] = "output=2"
        data = {
            "id": run["id"],
            "revision": paused["revision"],
            "simulation": self.preview(nodes, edges),
        }
        impact = workspace.request("run.impact", data)
        self.assertEqual(impact["affected"], ["read", "verify"])
        self.assertEqual(impact["blocked"], [])
        with self.assertRaises(ValueError):
            workspace.request("run.change", dict(data, recheck=["read"]))
        changed = workspace.request(
            "run.change", dict(data, recheck=impact["affected"])
        )
        self.assertEqual(changed["status"], "paused")
        wait = workspace.request("run.resume", {"id": run["id"]})
        self.assertEqual(wait["status"], "waiting")
        self.approve(wait["approval"])
        workspace.request("run.resume", {"id": run["id"]})
        done = self.settled()
        self.assertEqual(done["states"]["read"]["output"], 2)
        self.assertEqual(done["states"]["hold"]["status"], "skipped")

    def test_project_deny_also_covers_nested_connector_effects(self):
        connectors = self.home / ".config/agentc/connectors.json"
        connectors.parent.mkdir(parents=True)
        entry = {
            "kind": "cli",
            "argv": ["/usr/bin/true"],
            "effects": [{"operation": "github.push", "target": "demo"}],
        }
        connectors.write_text(json.dumps({"synthetic": entry}))
        connectors.chmod(0o600)
        token = self.preview(
            [
                {
                    "kind": "cli",
                    "id": "publish",
                    "connector": "synthetic",
                    "permissions": {"github": "deny"},
                }
            ]
        )
        run = self.call("start", simulation=token)
        self.approve(run["approval"])
        wait = self.call("resume", id=run["id"])
        self.assertEqual(wait["states"]["publish"]["reason"], "denied")
        self.assertEqual(wait["states"]["publish"]["attempt"], 0)

    def test_manual_failure_pauses_and_only_explicit_retry_repeats_local_work(self):
        node = {
            "id": "check",
            "kind": "code",
            "language": "python",
            "code": "raise ValueError()",
            "attempts": 2,
        }
        self.start([dict(node, failure="manual")])
        paused = self.settled()
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(paused["states"]["check"]["attempt"], 1)
        self.assertEqual(self.call("resume", id=paused["id"])["status"], "failure")
        self.start([dict(node, failure="retry")])
        failed = self.settled()
        self.assertEqual(failed["status"], "failure")
        self.assertEqual(failed["states"]["check"]["attempt"], 2)
        with self.assertRaises(ValueError):
            self.call("resume", id=paused["id"])

    def test_owner_can_retry_a_known_failure_within_limit(self):
        self.start(
            [
                {
                    "id": "lint",
                    "kind": "code",
                    "language": "python",
                    "code": "raise ValueError()",
                    "attempts": 2,
                    "failure": "manual",
                }
            ]
        )
        paused = self.settled()
        self.call("retry", id=paused["id"], node="lint", revision=paused["revision"])
        final = self.settled()
        self.assertEqual(final["states"]["lint"]["attempt"], 2)
        with self.assertRaises(ValueError):
            self.call("retry", id=final["id"], node="lint", revision=final["revision"])

    def test_changed_connector_never_consumes_the_pending_permission(self):
        connectors = self.home / ".config/agentc/connectors.json"
        connectors.parent.mkdir(parents=True)
        connectors.write_text(
            json.dumps({"test": {"kind": "cli", "argv": ["/usr/bin/true"]}})
        )
        connectors.chmod(0o600)
        token = self.preview([{"kind": "cli", "id": "lint", "connector": "test"}])
        run = self.call("start", simulation=token)
        self.approve(run["approval"])
        wait = self.call("resume", id=run["id"])
        self.approve(wait["states"]["lint"]["approval"])
        connectors.write_text(
            json.dumps({"test": {"kind": "cli", "argv": ["/usr/bin/false"]}})
        )
        self.call("resume", id=run["id"])
        result = self.settled()
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(result["states"]["lint"]["reason"], "connector changed")
        self.assertEqual(result["states"]["lint"]["attempt"], 0)

    def test_lost_result_after_stop_can_be_reconciled_without_restarting(self):
        run = self.start(
            [
                {
                    "id": "invalid",
                    "kind": "code",
                    "language": "python",
                    "code": "output='x'*100000; sum(range(5000000))",
                },
                {"id": "next", "kind": "approval"},
            ],
            [{"source": "invalid", "target": "next"}],
        )
        self.call("stop", id=run["id"])
        for _ in range(200):
            status = self.call("status")
            if status["states"]["invalid"]["status"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual(status["status"], "unknown")
        done = self.call(
            "decide",
            id=run["id"],
            revision=status["revision"],
            node="invalid",
            decision="failure",
        )
        self.assertEqual(done["status"], "stopped")
        self.assertEqual(done["states"]["next"]["attempt"], 0)

    def test_only_reviewed_saved_version_can_start_and_gate_a_run(self):
        token = self.preview([{"id": "go", "kind": "approval"}])
        with self.assertRaises(ValueError):
            self.call("start", simulation="stale")
        run = self.call("start", simulation=token)
        self.assertEqual(run["status"], "waiting")
        self.assertEqual(run["states"]["go"]["attempt"], 0)
        self.approve(run["approval"])
        gate = self.call("resume", id=run["id"])
        self.assertEqual(gate["states"]["go"]["status"], "waiting")
        with self.assertRaises(ValueError):
            self.call(
                "decide",
                id=run["id"],
                revision=run["revision"],
                node="go",
                decision="approve",
            )
        done = self.call(
            "decide",
            id=run["id"],
            revision=gate["revision"],
            node="go",
            decision="approve",
        )
        self.assertEqual(done["status"], "success")
        self.assertEqual(self.call("status"), done)
        self.assertEqual(self.call("list")[0]["id"], run["id"])
        self.root = self.home / "other"
        self.root.mkdir()
        self.assertEqual(self.call("status"), {})
