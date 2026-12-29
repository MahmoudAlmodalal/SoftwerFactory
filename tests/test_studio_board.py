import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import studio_board


class Board(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.board = {
            "columns": [{"id": "todo"}, {"id": "review", "local": "preview"}],
            "cards": [
                {"id": "f", "level": "feature", "title": "Reports", "column": "todo"},
                {
                    "id": "a",
                    "level": "task",
                    "title": "Build",
                    "column": "todo",
                    "parent": "f",
                    "tasks": ["build"],
                },
                {
                    "id": "b",
                    "level": "task",
                    "title": "Verify",
                    "column": "todo",
                    "parent": "f",
                    "tasks": ["verify"],
                },
            ],
        }

    def call(self, action, **data):
        return studio_board.request(
            self.root, self.home, "board." + action, {"board": self.board, **data}
        )

    def test_move_requests_review_once_and_never_writes_task_results(self):
        moved = self.call("move", id="a", column="review")
        self.assertEqual(moved["trigger"], "preview")
        self.board = moved["board"]
        self.assertEqual(
            self.board["cards"][1],
            {
                "id": "a",
                "level": "task",
                "title": "Build",
                "column": "review",
                "parent": "f",
                "tasks": ["build"],
            },
        )
        self.assertFalse(self.call("move", id="a", column="review")["trigger"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_prepare_is_read_only_and_proposes_only_explicit_safe_files(self):
        (self.root / "reports.py").write_text("pass")
        (self.root / ".env").touch()
        (self.root / "alias.py").symlink_to(self.root / "reports.py")
        self.board["cards"][1].update(
            title="Review reports.py .env alias.py ../private.py", tasks=[]
        )
        with patch("managers.shutil.which", return_value="/bin/codex"):
            result = self.call(
                "prepare",
                id="a",
                doc={"routing": {"allowed": ["codex"], "tokens": 700}},
            )
        node = result["workflow"]["nodes"][0]
        self.assertEqual(node["paths"], ["reports.py"])
        self.assertEqual(node["host"], "codex")
        self.assertEqual(result["tokens"], 700)
        self.assertEqual(result["environment"], {"codex": "git_required"})
        self.assertFalse((self.root / ".agentc").exists())
        self.assertFalse((self.home / ".config").exists())

    def test_prepare_keeps_planned_gates_and_never_claims_execution(self):
        self.board["cards"][1]["tasks"] = ["search-build"]
        doc = {
            "goal": "Search",
            "features": [
                {"id": "search", "title": "Search", "allowed_paths": ["search.py"]}
            ],
        }
        result = self.call("prepare", id="a", doc=doc)
        self.assertEqual(result["dependencies"], ["search-spec"])
        approval, build = result["workflow"]["nodes"]
        self.assertEqual(approval["kind"], "approval")
        self.assertEqual(build["tokens"], 4000)
        self.assertEqual(build["paths"], ["search.py"])
        self.assertNotIn("run", result)
        self.assertFalse((self.home / ".config").exists())

    def test_invalid_hierarchy_and_execution_claims_are_rejected(self):
        for field, value in [
            ("parent", "a"),
            ("parent", "b"),
            ("parent", "unknown"),
            ("column", "missing"),
            ("id", "f"),
            ("result", "passed"),
            ("permissions", {"start": "auto"}),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                board = deepcopy(self.board)
                board["cards"][1][field] = value
                studio_board.validate(board)

    def test_invalid_sync_bindings_cannot_alias_one_remote_issue(self):
        self.board["cards"][1]["issue"] = 7
        self.board["cards"][2]["issue"] = 7
        with self.assertRaises(ValueError):
            studio_board.validate(self.board)

    def test_workspace_saves_the_board_but_never_trusts_client_supplied_saved_data(
        self,
    ):
        from studio_api import Workspace

        api = Workspace(self.root, self.home)
        doc = {"goal": "Reports", "studio": {"board": self.board}}
        state = api.request("save", {"etag": api.state()["etag"], "doc": doc})
        self.assertEqual(state["saved"]["studio"]["board"], self.board)
        result = api.request(
            "board.move",
            {"board": self.board, "id": "b", "column": "review", "etag": state["etag"]},
        )
        self.assertEqual(result["trigger"], "preview")
        self.assertEqual(api.state()["saved"], doc)
        with self.assertRaises(ValueError):
            api.request(
                "board.pin",
                {
                    "board": self.board,
                    "id": "a",
                    "workflow": {"nodes": []},
                    "saved": {
                        "studio": {"board": self.board, "workflow": {"nodes": []}}
                    },
                },
            )
        self.board["cards"][1]["permissions"] = {"*": "auto"}
        with self.assertRaises(ValueError):
            api.request("save", {"etag": state["etag"], "doc": doc})

    def automatic_board(self):
        import json

        self.board["columns"][1]["local"] = "auto"
        self.board["columns"].append({"id": "ship", "local": "auto"})
        workflow = {"nodes": [{"kind": "approval", "id": "release"}], "edges": []}
        saved = {
            "goal": "Reports",
            "studio": {"board": self.board, "workflow": workflow},
        }
        answers = self.root / ".agentc/discovery/answers.json"
        answers.parent.mkdir(parents=True)
        answers.write_text(json.dumps(saved))
        return saved, workflow

    def test_automatic_transition_requires_operator_binding_and_dispatches_saved_workflow_once(
        self,
    ):
        import studio_run

        saved, workflow = self.automatic_board()

        def move(key):
            return self.call("move", id=key, column="review", saved=saved)

        unlinked = move("a")
        self.assertEqual(unlinked["trigger"], "preview")
        self.assertEqual(unlinked["reason"], "not_linked")
        self.call("pin", id="a", saved=saved, workflow=workflow)
        self.assertEqual(move("f")["reason"], "parent")
        started = move("a")
        self.assertEqual(started["run"]["status"], "waiting")
        self.assertTrue(started["run"]["approval"])
        self.assertTrue(move("a")["duplicate"])
        self.assertEqual(
            len(studio_run.request(self.root, self.home, "run.list", {})), 1
        )
        workflow["nodes"][0]["id"] = "changed"
        self.assertEqual(move("a")["trigger"], "preview")

    def test_independent_card_and_destination_can_start_the_same_workflow(self):
        import studio_run

        saved, workflow = self.automatic_board()
        for key in ("a", "b"):
            self.call("pin", id=key, saved=saved, workflow=workflow)
        for key, column in (("a", "review"), ("b", "review"), ("a", "ship")):
            with self.subTest(card=key, column=column):
                started = self.call("move", id=key, column=column, saved=saved)
                studio_run.request(
                    self.root, self.home, "run.stop", {"id": started["run"]["id"]}
                )
                self.assertTrue(
                    self.call("move", id=key, column=column, saved=saved)["duplicate"]
                )

    def test_refused_dispatch_can_retry_after_active_run_stops(self):
        import studio_run

        saved, workflow = self.automatic_board()
        for key in ("a", "b"):
            self.call("pin", id=key, saved=saved, workflow=workflow)
        first = self.call("move", id="a", column="review", saved=saved)["run"]
        with self.assertRaisesRegex(ValueError, "Finish or stop"):
            self.call("move", id="b", column="review", saved=saved)
        studio_run.request(self.root, self.home, "run.stop", {"id": first["id"]})
        second = self.call("move", id="b", column="review", saved=saved)
        self.assertNotEqual(second["run"]["id"], first["id"])

    def test_github_echo_of_a_local_move_cannot_launch_another_run(self):
        import json

        import studio_permissions
        import studio_run

        saved, workflow = self.automatic_board()
        saved["studio"]["github"] = {"enabled": True, "repo": "org/demo"}
        self.board["columns"][0]["status"] = "Todo"
        self.board["columns"][1].update(github="auto", status="Review")
        self.board["cards"][1].update(issue=7, item="PVTI_1")
        self.board["levels"] = ["task"]
        (self.root / ".agentc/discovery/answers.json").write_text(json.dumps(saved))
        self.call("pin", id="a", saved=saved, workflow=workflow)
        run = self.call("move", id="a", column="review", saved=saved)["run"]
        studio_run.request(self.root, self.home, "run.stop", {"id": run["id"]})
        studio_permissions.request(
            self.root,
            self.home,
            "permission.policy",
            {"rules": {"github.board": "auto"}},
        )
        remote = Issue()
        args = {"id": "a", "board": self.board, "saved": saved}
        review = studio_board.request(
            self.root, self.home, "board.sync", args, github=remote
        )["review"]
        args.update(review=review, choices={"title": "remote", "column": "remote"})
        echo = studio_board.request(
            self.root, self.home, "board.apply", args, github=remote
        )
        self.assertTrue(echo.get("duplicate"))
        self.assertEqual(
            len(studio_run.request(self.root, self.home, "run.list", {})), 1
        )

    def test_parent_preview_proposes_unique_leaves_in_dependency_order(self):
        doc = {
            "mode": "feature",
            "goal": "Reports",
            "features": [
                {"id": "reports", "title": "Reports", "allowed_paths": ["reports.py"]}
            ],
            "routing": {"tokens": 9000},
        }
        self.board["cards"][1]["tasks"] = ["reports-review"]
        self.board["cards"][2]["tasks"] = ["reports-review", "reports-build"]
        result = self.call("preview", id="f", doc=doc)
        self.assertEqual(result["tokens"], 9000)
        graph = result["workflow"]
        self.assertEqual(
            [node["kind"] for node in graph["nodes"]], ["approval", "agent", "review"]
        )
        self.assertEqual(graph["nodes"][1]["paths"], ["reports.py"])
        self.assertNotIn("agent", graph["nodes"][1])
        self.assertNotIn("host", graph["nodes"][0])
        self.assertNotIn("host", graph["nodes"][2])
        self.assertEqual(
            [node["id"] for node in graph["nodes"]],
            ["reports-spec", "reports-build", "reports-review"],
        )
        self.assertEqual(
            graph["edges"][0],
            {"source": "reports-spec", "target": "reports-build", "on": "success"},
        )
        self.assertEqual(result["dependencies"], ["reports-spec"])
        self.assertNotIn("workflow", doc)
        self.board["cards"][2]["tasks"] = ["stale"]
        with self.assertRaises(ValueError):
            self.call("preview", id="f", doc=doc)

    def test_split_and_merge_preserve_work_without_duplicate_assignments(self):
        self.board["cards"][1]["tasks"].append("spec")
        self.board = self.call("split", id="a", titles=["Implementation", "Tests"])[
            "board"
        ]
        children = [c for c in self.board["cards"] if c.get("parent") == "a"]
        self.assertEqual([c["tasks"] for c in children], [["build"], ["spec"]])
        self.assertEqual(children[0]["level"], "subtask")
        with self.assertRaises(ValueError):
            self.call("merge", id="a", other=children[0]["id"])
        combined = self.call("merge", id=children[0]["id"], other=children[1]["id"])[
            "board"
        ]
        self.assertEqual(combined["cards"][-1]["tasks"], ["build", "spec"])
        self.assertEqual(len(combined["cards"]), 4)

    def sync(self, action="sync", **data):
        import studio_permissions

        saved = {
            "studio": {
                "board": self.board,
                "github": {"enabled": True, "repo": "org/demo"},
            }
        }

        def submit():
            return studio_board.request(
                self.root,
                self.home,
                "board." + action,
                {"id": "a", "board": self.board, "saved": saved, **data},
                github=self.remote,
            )

        pending = submit()
        self.assertEqual(pending["approval"]["reason"], "pending")
        studio_permissions.request(
            self.root,
            self.home,
            "permission.approve",
            {"id": pending["approval"]["id"], "duration": "once"},
        )
        return submit()

    def test_sync_reviews_conflicts_and_pulls_and_pushes_independent_fields(self):
        self.remote = Issue()
        self.board["levels"] = ["task"]
        self.board["cards"][1]["issue"] = 7
        first = self.sync()["review"]
        self.assertEqual(first["conflicts"], ["title"])
        with self.assertRaises(ValueError):
            self.call("sync", id="a", saved={})
        result = self.sync("apply", review=first, choices={"title": "remote"})
        self.board = result["board"]
        card = self.board["cards"][1]
        self.assertEqual(card["title"], "Remote")
        card["title"] = "Edited locally"
        self.remote.issue["state"] = "closed"
        plan = self.sync()["review"]
        self.assertEqual(plan["conflicts"], [])
        self.assertEqual(self.remote.issue["title"], "Remote")
        updated = self.sync("apply", review=plan)["board"]
        self.assertEqual(updated["cards"][1]["state"], "closed")
        self.assertEqual(self.remote.issue["title"], "Edited locally")
        self.assertEqual(self.remote.writes, [{"title": "Edited locally"}])
        self.board["levels"] = ["feature"]
        with self.assertRaises(ValueError):
            self.sync()

    def test_optional_description_sync_preserves_tracker_binding(self):
        self.remote = Issue()
        self.board["levels"] = ["task"]
        self.board["cards"][1].update(issue=7, title="Remote", description="")
        self.remote.issue["body"] = "Remote description"
        first = self.sync()["review"]
        self.assertEqual(first["conflicts"], ["description"])
        self.board = self.sync(
            "apply", review=first, choices={"description": "remote"}
        )["board"]
        self.assertEqual(self.board["cards"][1]["description"], "Remote description")
        self.board["cards"][1]["description"] = "Local edit"
        self.board = self.sync("apply", review=self.sync()["review"])["board"]
        self.assertEqual(self.remote.writes, [{"body": "Local edit"}])
        self.board["cards"][1]["description"] = "Another local edit"
        for body in ["Updated\n<!-- AgentC T44 -->", "<!-- agentc:T44 -->"]:
            self.remote.issue["body"] = body
            with self.assertRaisesRegex(ValueError, "tracker"):
                self.sync(
                    "apply",
                    review=self.sync()["review"],
                    choices={"description": "local"},
                )
        self.assertEqual(len(self.remote.writes), 1)

    def test_github_apply_cannot_bypass_a_read_denial(self):
        import studio_permissions

        self.board["levels"] = ["task"]
        self.board["cards"][1]["issue"] = 7
        saved = {
            "studio": {
                "board": self.board,
                "github": {"enabled": True, "repo": "org/demo"},
            }
        }
        studio_permissions.request(
            self.root,
            self.home,
            "permission.policy",
            {"rules": {"github.board.read": "deny", "github.board.write": "auto"}},
        )
        result = studio_board.request(
            self.root,
            self.home,
            "board.apply",
            {"id": "a", "board": self.board, "saved": saved, "review": {}},
            github=Issue(),
        )
        self.assertEqual(result["approval"]["reason"], "denied")

    def test_github_project_moves_only_trigger_configured_source_and_stale_review_stops(
        self,
    ):
        self.remote = Issue()
        self.board["levels"] = ["task"]
        self.board["columns"][0]["status"] = "Todo"
        self.board["columns"][1].update(status="Review", github="preview")
        self.board["cards"][1].update(issue=7, item="PVTI_1", pr=8)
        review = self.sync()["review"]
        self.assertEqual(review["pr"], "open")
        choices = {"title": "remote", "column": "remote"}
        self.remote.issue["title"] = "Later"
        with self.assertRaises(ValueError):
            self.sync("apply", review=review, choices=choices)
        result = self.sync("apply", review=self.sync()["review"], choices=choices)
        self.assertEqual(result["trigger"], "preview")
        self.board = result["board"]
        self.assertEqual(self.board["cards"][1]["column"], "review")
        self.assertEqual(
            self.sync("apply", review=self.sync()["review"])["trigger"], ""
        )
        self.board = self.call("move", id="a", column="todo")["board"]
        self.sync("apply", review=self.sync()["review"])
        self.assertEqual(self.remote.status, "Todo")


class Issue:
    def __init__(self):
        self.issue = {
            "number": 7,
            "title": "Remote",
            "state": "open",
            "body": "",
            "node_id": "I1",
        }
        self.writes = []
        self.status = "Review"

    def graphql(self, query, variables):
        if "mutation" in query:
            self.status = variables["option"]
            return {
                "updateProjectV2ItemFieldValue": {"projectV2Item": {"id": "PVTI_1"}}
            }
        return {
            "node": {
                "project": {
                    "id": "project",
                    "field": {
                        "id": "status",
                        "options": [{"id": x, "name": x} for x in ["Todo", "Review"]],
                    },
                },
                "content": {"id": "I1"},
                "fieldValueByName": {"name": self.status},
            }
        }

    def api(self, path, method="GET", payload=None):
        if path == "pulls/8":
            return {"number": 8, "state": "open"}
        assert path == "issues/7"
        if method == "PATCH":
            self.writes.append(payload)
            self.issue.update(payload)
        return self.issue.copy()
