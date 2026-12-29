import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import workflow


def node(name, kind="agent", **options):
    return {"id": name, "kind": kind, **options}


def edge(source, target, on="success", **options):
    return {"source": source, "target": target, "on": on, **options}


class WorkflowTest(unittest.TestCase):
    def test_group_fanout_respects_the_256_step_simulation_limit(self):
        wide = {"nodes": [node(f"task{i}") for i in range(129)]}
        with self.assertRaisesRegex(ValueError, "256 steps"):
            workflow.compile_graph(
                {
                    "nodes": [
                        node("a", "group", graph=wide),
                        node("b", "group", graph=wide),
                    ],
                    "edges": [edge("a", "b")],
                }
            )

    def test_nested_conditions_resolve_local_outputs_and_external_facts(self):
        local = {"field": "compute.report.ok", "value": True}
        external = {"field": "project.enabled", "value": True}
        check = {
            "nodes": [
                node("compute", "code"),
                node("pass", "condition", when=local),
                node("enabled", "condition", when=external),
            ],
            "edges": [edge("compute", "pass"), edge("pass", "enabled", "yes")],
        }
        group = {"nodes": [node("inner", "group", graph=check)]}
        graph = workflow.compile_graph(
            {
                "nodes": [
                    node("choose", "condition", when=external),
                    node("first", "group", graph=group),
                    node("second", "group", graph=group),
                ],
                "edges": [
                    edge("choose", "first", "yes"),
                    edge("choose", "second", "no"),
                ],
            }
        )
        states = {"choose": {"status": "success"}}
        self.assertEqual(
            workflow.advance(graph, states, {})["ready"], ["first--inner--compute"]
        )
        facts = {
            "first--inner--compute": {"report": {"ok": True}},
            "project": {"enabled": True},
        }
        conditions = {
            n["id"]: n["when"] for n in graph["nodes"] if n["kind"] == "condition"
        }
        self.assertTrue(workflow.evaluate(conditions["first--inner--pass"], facts))
        self.assertFalse(workflow.evaluate(conditions["second--inner--pass"], facts))
        self.assertTrue(workflow.evaluate(conditions["first--inner--enabled"], facts))
        self.assertEqual(local["field"], "compute.report.ok")

    def test_repair_paths_get_bounded_attempts_without_overriding_explicit_limits(self):
        graph = workflow.compile_graph(
            {
                "nodes": [
                    node("start"),
                    node("build"),
                    node("test", attempts=1),
                    node("review"),
                ],
                "edges": [
                    edge("start", "build"),
                    edge("build", "test"),
                    edge("test", "review"),
                    edge("review", "build", "failure", repair=5),
                ],
            }
        )
        self.assertEqual([n.get("attempts") for n in graph["nodes"]], [None, 3, 1, 3])

    def test_skipping_a_failed_dependency_does_not_unlock_a_later_join(self):
        graph = workflow.compile_graph(
            {
                "nodes": [
                    node("gate", "approval"),
                    node("build"),
                    node("docs"),
                    node("deliver"),
                ],
                "edges": [
                    edge("gate", "build"),
                    edge("build", "deliver"),
                    edge("docs", "deliver"),
                ],
            }
        )
        states = {"gate": {"status": "failure"}, "docs": {"status": "success"}}
        plan = workflow.advance(graph, states, {})
        self.assertEqual(plan["ready"], [])
        self.assertEqual(plan["failed"], ["gate"])
        self.assertEqual(plan["skipped"], ["build", "deliver"])
        states["build"] = {"status": "skipped"}
        self.assertEqual(workflow.advance(graph, states, {})["ready"], [])

    def test_repair_cannot_reopen_a_task_with_exhausted_attempts(self):
        graph = workflow.compile_graph(
            {
                "nodes": [node("build", attempts=1), node("review", attempts=3)],
                "edges": [
                    edge("build", "review"),
                    edge("review", "build", "failure", repair=2),
                ],
            }
        )
        states = {
            "build": {"status": "success", "attempt": 1},
            "review": {"status": "failure", "attempt": 1},
        }
        plan = workflow.advance(graph, states, {})
        self.assertEqual(plan["reset"], [])
        self.assertEqual(plan["failed"], ["review"])

    def test_unmetered_steps_accept_zero_tokens_but_reject_negative_cost(self):
        graph = {"nodes": [node("gate", "approval", tokens=0)]}
        self.assertEqual(workflow.compile_graph(graph), {**graph, "edges": []})
        with self.assertRaises(ValueError):
            workflow.compile_graph({"nodes": [node("build", tokens=-1)]})

    def test_group_can_be_reused_with_all_entry_and_exit_dependencies(self):
        pair = {"nodes": [node("api"), node("web")]}
        graph = workflow.compile_graph(
            {
                "nodes": [
                    node("one", "group", graph=pair),
                    node("two", "group", graph=pair),
                ],
                "edges": [edge("one", "two")],
            }
        )
        self.assertEqual(
            workflow.advance(graph, {}, {})["ready"], ["one--api", "one--web"]
        )
        states = {"one--api": {"status": "success"}, "one--web": {"status": "running"}}
        self.assertEqual(workflow.advance(graph, states, {})["ready"], [])
        states["one--web"]["status"] = "success"
        self.assertEqual(
            workflow.advance(graph, states, {})["ready"], ["two--api", "two--web"]
        )
        self.assertEqual(pair["nodes"][0]["id"], "api")
        for nodes in (
            [node("g", "group")],
            [node("g", "group", graph=pair), node("g--api")],
        ):
            with self.assertRaises(ValueError):
                workflow.compile_graph({"nodes": nodes})

    def test_conditions_use_data_only_and_missing_facts_never_match(self):
        facts = {"gate": {"passed": True, "score": 8, "tags": ["ui"]}}
        for field, op, value, result in (
            ("gate.score", "gte", 8, True),
            ("gate.score", "lt", 10, True),
            ("gate.tags", "contains", "ui", True),
            ("gate.score", "gt", "7", False),
            ("gate.passed", "eq", 1, False),
            ("gate.missing", "ne", 1, False),
            ("gate.passed", "exists", None, True),
        ):
            when = {"field": field, "op": op, "value": value}
            self.assertIs(workflow.evaluate(when, facts), result)
        for bad in (
            None,
            {},
            {"field": "ok"},
            {"field": "ok", "op": "exec", "value": "code"},
        ):
            with self.assertRaises(ValueError):
                workflow.compile_graph(
                    {"nodes": [node("route", "condition", when=bad)]}
                )

    def test_graph_requires_distinct_valid_nodes_and_bounded_task_options(self):
        for bad in (
            None,
            {},
            {"nodes": []},
            {"nodes": [node("a")], "edges": None},
            {"nodes": [node("a"), node("a")]},
        ):
            with self.subTest(graph=bad), self.assertRaises(ValueError):
                workflow.compile_graph(bad)
        for bad in (
            None,
            {},
            node("a", "other"),
            node("../a"),
            node("a", tokens=True),
            node("a", attempts=4),
            node("a", paths="src"),
            node("a", paths=[1]),
        ):
            with self.subTest(node=bad), self.assertRaises(ValueError):
                workflow.compile_graph({"nodes": [bad]})

    def test_invalid_edges_cannot_disable_dependencies_or_create_unbounded_loops(self):
        for bad in (
            edge("a", "missing"),
            edge("bad", "b"),
            edge("b", "a"),
            edge("a", "b", "typo"),
            edge("a", "b", "failure", repair=1),
            edge("b", "a", "success", repair=1),
            edge("a", "b"),
            edge("b", "a", "failure", repair=True),
            edge("b", "a", "failure", repair=0),
            edge("b", "a", "failure", repair=1.5),
            {},
            None,
        ):
            with self.subTest(edge=bad), self.assertRaises(ValueError):
                workflow.compile_graph(
                    {"nodes": [node("a"), node("b")], "edges": [edge("a", "b"), bad]}
                )

    def test_repair_reopens_only_the_failed_path_and_stops_at_limit(self):
        graph = workflow.compile_graph(
            {
                "nodes": [node("build"), node("test"), node("review"), node("other")],
                "edges": [
                    edge("build", "test"),
                    edge("test", "review"),
                    edge("build", "other"),
                    edge("review", "build", "failure", repair=1),
                ],
            }
        )
        states = {
            name: {"status": "success", "attempt": 1}
            for name in ("build", "test", "other")
        }
        states["review"] = {"status": "failure", "attempt": 1}
        decision = workflow.advance(graph, states, {})
        self.assertEqual(decision["reset"], ["build", "test", "review"])
        self.assertEqual(decision["ready"], [])
        self.assertEqual(decision["failed"], [])
        states["review"]["attempt"] = 2
        decision = workflow.advance(graph, states, {})
        self.assertEqual(decision["reset"], [])
        self.assertEqual(decision["failed"], ["review"])

    def test_failure_handler_and_cleanup_run_after_failure(self):
        graph = workflow.compile_graph(
            {
                "nodes": [node("review", "review"), node("fix"), node("cleanup")],
                "edges": [
                    edge("review", "fix", "failure"),
                    edge("review", "cleanup", "always"),
                ],
            }
        )
        states = {"review": {"status": "failure"}}
        decision = workflow.advance(graph, states, {})
        self.assertEqual(decision["ready"], ["fix", "cleanup"])
        self.assertEqual(decision["failed"], [])
        states["fix"] = {"status": "failure"}
        self.assertEqual(workflow.advance(graph, states, {})["failed"], ["fix"])

    def test_condition_skips_entire_inactive_path_then_joins(self):
        graph = workflow.compile_graph(
            {
                "nodes": [
                    node("join"),
                    node("test"),
                    node("build"),
                    node("fix"),
                    node("choice", "condition", when={"field": "ok", "value": True}),
                ],
                "edges": [
                    edge("choice", "build", "yes"),
                    edge("choice", "fix", "no"),
                    edge("build", "test"),
                    edge("test", "join"),
                    edge("fix", "join"),
                ],
            }
        )
        states = {"choice": {"status": "failure"}}
        decision = workflow.advance(graph, states, {})
        self.assertEqual(decision["ready"], ["fix"])
        self.assertCountEqual(decision["skipped"], ["build", "test"])
        self.assertEqual(decision["failed"], [])
        states["fix"] = {"status": "success"}
        self.assertEqual(workflow.advance(graph, states, {})["ready"], ["join"])

    def test_parallel_tasks_join_only_after_every_dependency_succeeds(self):
        graph = workflow.compile_graph(
            {
                "nodes": [node("approval", "approval"), node("api"), node("web")],
                "edges": [
                    {"source": "api", "target": "approval"},
                    edge("web", "approval"),
                ],
            }
        )
        self.assertEqual(workflow.advance(graph, {}, {})["ready"], ["api", "web"])
        states = {"api": {"status": "success"}}
        for status in ("running", "waiting", "unknown", "pending", "failure"):
            states["web"] = {"status": status}
            self.assertNotIn("approval", workflow.advance(graph, states, {})["ready"])
        states["web"] = {"status": "success"}
        self.assertEqual(workflow.advance(graph, states, {})["ready"], ["approval"])
