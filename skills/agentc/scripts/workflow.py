"""Pure workflow planning. Dispatch and persistence belong to the runtime."""

import operator
import re
from collections import defaultdict
from graphlib import TopologicalSorter

MAX_STEPS = 256
KINDS = (
    "agent",
    "approval",
    "condition",
    "check",
    "code",
    "cli",
    "api",
    "mcp",
    "github",
    "group",
    "review",
)
COMPARISONS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
}


def evaluate(when, facts):
    """Resolve dotted keys in JSON objects. Missing or incompatible inputs fail closed."""
    if not isinstance(when, dict) or not isinstance(when.get("field"), str):
        raise ValueError("Expected a condition field")  # noqa: TRY004 - invalid workflow document
    path = when["field"].split(".")
    op = when.get("op", "eq")
    if not all(path) or op not in (*COMPARISONS, "contains", "exists"):
        raise ValueError("Invalid condition field or operator")
    if op != "exists" and "value" not in when:
        raise ValueError("Expected a condition value")
    actual = facts
    for key in path:
        if not isinstance(actual, dict) or key not in actual:
            return False
        actual = actual[key]
    if op == "exists":
        return True
    value = when["value"]
    if op == "contains":
        if isinstance(actual, list):
            return value in actual
        return (
            isinstance(actual, (str, dict))
            and isinstance(value, str)
            and value in actual
        )
    numeric = type(actual) in (int, float) and type(value) in (int, float)
    if not numeric and (op not in ("eq", "ne") or type(actual) is not type(value)):
        return False
    return COMPARISONS[op](actual, value)


def _validate_node(node):
    name = node.get("id") if isinstance(node, dict) else None
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name):
        raise ValueError("Invalid node id")
    if node.get("kind") not in KINDS:
        raise ValueError(f"Unknown node kind at {name}")
    if node["kind"] == "condition":
        evaluate(node.get("when"), {})
    tokens = node.get("tokens", 0)
    attempts = node.get("attempts", 1)
    if type(tokens) is not int or tokens < 0:
        raise ValueError(f"Invalid tokens at {name}")
    if type(attempts) is not int or not 1 <= attempts <= 3:
        raise ValueError(f"Invalid attempts at {name}")
    paths = node.get("paths", [])
    if not isinstance(paths, list) or not all(isinstance(p, str) and p for p in paths):
        raise ValueError(f"Invalid paths at {name}")
    return name


def compile_graph(graph):
    """Expand embedded groups, normalize outcomes, and order the forward DAG."""
    return _compile(graph, 0)


def _compile(graph, depth):
    if depth > 16:
        raise ValueError("Workflow group nesting exceeds 16")
    if (
        not isinstance(graph, dict)
        or not isinstance(graph.get("nodes"), list)
        or not graph["nodes"]
    ):
        raise ValueError("Expected nonempty workflow nodes")
    if not isinstance(graph.get("edges", []), list):
        raise ValueError("Expected an edge list")  # noqa: TRY004 - invalid workflow document
    if len(graph["nodes"]) > MAX_STEPS:
        raise ValueError(f"Workflow exceeds {MAX_STEPS} steps")
    nodes = {}
    for node in graph["nodes"]:
        name = _validate_node(node)
        if name in nodes:
            raise ValueError(f"Duplicate node {name}")
        nodes[name] = node
    order = TopologicalSorter({name: () for name in nodes})
    edges = []
    seen = set()
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            raise ValueError("Expected an edge object")  # noqa: TRY004 - invalid workflow document
        source, target = edge.get("source"), edge.get("target")
        if not all(isinstance(key, str) and key in nodes for key in (source, target)):
            raise ValueError("Edge refers to an unknown node")
        if (source, target) in seen:
            raise ValueError(f"Duplicate edge {source} -> {target}")
        seen.add((source, target))
        on = edge.get("on", "success")
        if on not in ("success", "failure", "always", "yes", "no"):
            raise ValueError(f"Unknown edge outcome at {source}")
        edges.append({**edge, "on": {"yes": "success", "no": "failure"}.get(on, on)})
        if "repair" in edge:
            if (
                on not in ("failure", "no")
                or type(edge["repair"]) is not int
                or edge["repair"] <= 0
            ):
                raise ValueError(f"Expected bounded failure repair at {source}")
        else:
            order.add(target, source)
    ordered = [nodes[name] for name in order.static_order()]
    if any(n["kind"] == "group" for n in ordered):
        return _expand_groups(graph, ordered, edges, depth)
    limits = defaultdict(int)
    for edge, path in _repair_paths(edges):
        for name in path:
            limits[name] = min(3, max(limits[name], 1 + edge["repair"]))
    steps = [
        {"attempts": limits[n["id"]], **n} if n["id"] in limits else n for n in ordered
    ]
    return {**graph, "nodes": steps, "edges": edges}


def _expand_groups(graph, nodes, edges, depth):
    flat, links, entries, exits = [], [], {}, {}
    size = len(nodes)
    for node in nodes:
        name = node["id"]
        if node["kind"] != "group":
            flat.append(node)
            entries[name] = exits[name] = [name]
            continue
        group = _compile(node.get("graph"), depth + 1)
        # Enforce the simulation limit before multiplying group exits by entries.
        size += len(group["nodes"]) - 1
        if size > MAX_STEPS:
            raise ValueError(f"Workflow exceeds {MAX_STEPS} steps")
        ids = {n["id"]: f"{name}--{n['id']}" for n in group["nodes"]}
        for step in group["nodes"]:
            child = {**step, "id": ids[step["id"]]}
            if step["kind"] == "condition":
                when = step["when"]
                key, dot, rest = when["field"].partition(".")
                if key in ids:
                    child["when"] = {**when, "field": ids[key] + dot + rest}
            flat.append(child)
        sources, targets = set(), set()
        for link in group["edges"]:
            source, target = link["source"], link["target"]
            links.append({**link, "source": ids[source], "target": ids[target]})
            if "repair" not in link:
                sources.add(source)
                targets.add(target)
        entries[name] = [ids[n] for n in ids if n not in targets]
        exits[name] = [ids[n] for n in ids if n not in sources]
    for edge in edges:
        for source in exits[edge["source"]]:
            for target in entries[edge["target"]]:
                links.append({**edge, "source": source, "target": target})
    return _compile({**graph, "nodes": flat, "edges": links}, depth)


def _reachable(start, links):
    seen, todo = set(), [start]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo.extend(links[name])
    return seen


def _repair_paths(edges):
    parents, children = defaultdict(list), defaultdict(list)
    repairs = []
    for edge in edges:
        source, target = edge["source"], edge["target"]
        if "repair" in edge:
            repairs.append(edge)
            continue
        parents[target].append(source)
        children[source].append(target)
    for edge in repairs:
        path = _reachable(edge["source"], parents) & _reachable(
            edge["target"], children
        )
        if not path:
            raise ValueError("Repair must return to an ancestor")
        yield edge, path


def advance(graph, states, facts):
    """Plan one transition on a compiled graph. The runtime evaluates ready conditions."""
    incoming = defaultdict(list)
    handlers = defaultdict(list)
    for edge in graph["edges"]:
        if "repair" in edge:
            continue
        incoming[edge["target"]].append(edge)
        if edge["on"] == "failure":
            handlers[edge["source"]].append(edge["target"])
    ready, skipped, failed = [], [], []
    status = {key: state["status"] for key, state in states.items()}
    for edge, path in _repair_paths(graph["edges"]):
        source = edge["source"]
        if (
            status.get(source) == "failure"
            and states[source].get("attempt", 1) <= edge["repair"]
        ):
            steps = [n for n in graph["nodes"] if n["id"] in path]
            if any(
                states.get(n["id"], {}).get("attempt", 0) >= n.get("attempts", 3)
                for n in steps
            ):
                continue
            reset = [n["id"] for n in steps]
            return {"ready": [], "skipped": [], "failed": [], "reset": reset}
    for node in graph["nodes"]:
        name = node["id"]
        if status.get(name, "pending") != "pending":
            continue
        parents = incoming[name]
        active = [e for e in parents if status.get(e["source"]) != "skipped"]
        if any(status.get(e["source"]) not in ("success", "failure") for e in active):
            continue
        if (
            not parents
            or active
            and all(e["on"] in ("always", status[e["source"]]) for e in active)
        ):
            ready.append(name)
        else:
            skipped.append(name)
            status[name] = "skipped"
    for node in graph["nodes"]:
        name = node["id"]
        if (
            node["kind"] != "condition"
            and status.get(name) == "failure"
            and all(status.get(target) == "skipped" for target in handlers[name])
        ):
            failed.append(name)
    # A join can ignore an inactive branch, but never an unmet prerequisite.
    blocked = set(failed)
    if blocked:
        for node in graph["nodes"]:
            name = node["id"]
            if not any(
                e["source"] in blocked and e["on"] == "success" for e in incoming[name]
            ):
                continue
            if name in ready:
                ready.remove(name)
                skipped.append(name)
                status[name] = "skipped"
            if status.get(name) == "skipped":
                blocked.add(name)
    return {"ready": ready, "skipped": skipped, "failed": failed, "reset": []}
