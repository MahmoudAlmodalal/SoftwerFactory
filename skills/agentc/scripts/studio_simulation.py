"""Read-only preview of exactly the graph the coordinator will consume."""

import subprocess
from copy import deepcopy
from pathlib import PurePosixPath

import studio_elements
import studio_memory
import studio_permissions
import studio_profiles
import subscription
import workflow
from customize import check, settings
from design_gate import fingerprint


def _layers(graph):
    prior = {node["id"]: set() for node in graph["nodes"]}
    for edge in graph["edges"]:
        if "repair" not in edge:
            prior[edge["target"]].add(edge["source"])
    waves = []
    done = set()
    while len(done) < len(prior):
        wave = [key for key, deps in prior.items() if key not in done and deps <= done][
            : graph["parallel"]
        ]
        check(wave, "Circular workflow")
        waves.append(wave)
        done.update(wave)
        for key in wave:
            prior[key].update(set().union(*(prior[parent] for parent in prior[key])))
    conflicts = []
    writers = []
    for node in graph["nodes"]:
        paths = {PurePosixPath(x) for x in node["paths"]}
        for path in paths:
            check(
                path.parts
                and not path.is_absolute()
                and not {"..", ".git", ".agentc", ".agentc-data"} & set(path.parts),
                "Invalid write path",
            )
        for earlier, claimed in writers:
            if earlier in prior[node["id"]]:
                continue
            overlap = sorted(
                {
                    str(max([a, b], key=lambda p: len(p.parts)))
                    for a in paths
                    for b in claimed
                    if a.is_relative_to(b) or b.is_relative_to(a)
                }
            )
            if overlap:
                conflicts.append(
                    {"source": earlier, "target": node["id"], "paths": overlap}
                )
        if paths:
            writers.append((node["id"], paths))
    return waves, conflicts


def _restrict(graph, inherited, depth=0):
    check(
        depth <= 16
        and isinstance(graph, dict)
        and isinstance(graph.get("nodes"), list)
        and len(graph["nodes"]) <= 256,
        "Invalid workflow",
    )
    for node in graph["nodes"]:
        check(isinstance(node, dict), "Invalid node")
        node.pop("x", None)
        node.pop("y", None)
        rules = dict(inherited)
        for scope in (
            ("permissions", "agentPermissions", "elementPermissions")
            if node.get("kind") == "group"
            else ("permissions",)
        ):
            studio_permissions.validate(node.get(scope, {}))
            for k, v in node.get(scope, {}).items():
                rules[k] = max(
                    v, rules.get(k, "auto"), key=studio_permissions.MODES.index
                )
        if rules:
            node["permissions"] = rules
        if node.get("kind") == "group":
            _restrict(node.get("graph"), rules, depth + 1)


def _head(root):
    if not (root / ".git").exists():
        return None
    return subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=root,
        text=True,
        check=False,
        capture_output=True,
        timeout=5,
    ).stdout.strip()


def _alternatives(config, node):
    result = []
    for name in node.get("fallback", []):
        other = studio_profiles.resolve(config, {"kind": "agent", "agent": name})
        check(other.get("host") in subscription.COMMANDS, "Unknown fallback host")
        subscription.command(other["host"], other.get("model") or None)
        perms = dict(node.get("agentPermissions", {}))
        for op, mode in other.get("agentPermissions", {}).items():
            perms[op] = max(
                mode, perms.get(op, "auto"), key=studio_permissions.MODES.index
            )
        result.append(
            {
                "host": other["host"],
                "agent": name,
                "model": other.get("model"),
                "agentPermissions": perms,
            }
        )
    return result


def preview(root, home, doc):
    config = doc["studio"]
    raw = deepcopy(config["workflow"])
    _restrict(raw, {})
    graph = workflow.compile_graph(raw)
    check(len(graph["nodes"]) <= 256, "Workflow exceeds 256 steps")
    blockers = []
    if raw.get("factoryVersion") == 1:
        import factory
        from studio_api import Workspace

        projection = factory.projection(Workspace(root, home).plan(doc, preview=True))
        expected = projection["workflow"]
        if any(raw[k] != expected[k] for k in ("nodes", "edges")):
            blockers.append("تغيّرت خطة المصنع. حدّث الخطوات من المتطلبات وراجعها قبل التنفيذ.")
        for issue in sorted({b for row in projection["blockers"].values() for b in row}):
            blockers.append("Factory · " + issue)
    routing = {**settings(config)["routing"], **doc.get("routing", {})}
    ceiling = routing.get("tokens")
    check(
        ceiling is None or type(ceiling) is int and ceiling > 0,
        "Invalid project ceiling",
    )
    budget = raw.get("budget", ceiling or 0)
    check(type(budget) is int and budget >= 0, "Invalid workflow budget")
    graph.update(
        budget=budget,
        parallel=raw.get("parallel", 1),
        failure=raw.get("failure", "stop"),
        facts=raw.get("facts", {}),
    )
    check(
        type(graph["parallel"]) is int and 1 <= graph["parallel"] <= 8,
        "Parallelism must be 1–8",
    )
    check(
        graph["failure"] in ("stop", "continue") and isinstance(graph["facts"], dict),
        "Invalid workflow options",
    )
    for index, item in enumerate(graph["nodes"]):
        node = studio_profiles.resolve(config, item)
        graph["nodes"][index] = node
        node.setdefault("tokens", 0)
        node.setdefault("attempts", 1)
        node.setdefault("paths", [])
        for scope in ("permissions", "agentPermissions", "elementPermissions"):
            studio_permissions.validate(node.get(scope, {}))
        if node["kind"] == "agent":
            node["alternatives"] = _alternatives(config, node)
            node = studio_memory.apply(config.get("memory", {}), node)
            graph["nodes"][index] = node
            check(
                type(node["tokens"]) is int and node["tokens"] >= 0,
                "Invalid agent budget",
            )
            if not (
                node["tokens"]
                and node["paths"]
                and node.get("prompt")
                and node.get("host") in subscription.COMMANDS
            ):
                blockers.append(
                    node["id"] + " · Set host, prompt, allowed paths and token ceiling"
                )
            else:
                subscription.command(node["host"], node.get("model") or None)
        if node["kind"] == "code":
            node.setdefault("language", "python")
            if (
                node["language"] not in ("python", "javascript")
                or not isinstance(node.get("code"), str)
                or not node["code"].strip()
            ):
                blockers.append(node["id"] + " · Missing code or unsupported language")
            if node["language"] == "javascript" and not studio_elements.engine():
                blockers.append(node["id"] + " · Install quickjs")
        if node["kind"] in ("cli", "mcp", "api"):
            try:
                node["pin"], entry = studio_elements.connector(root, home, node)
                node["destination"] = (
                    entry.get("url") or entry.get("tool") or entry["argv"][0]
                )
            except (ValueError, OSError, KeyError, TypeError) as exc:
                blockers.append(node["id"] + " · " + str(exc))
    waves, conflicts = _layers(graph)
    estimate = sum(n["tokens"] for n in graph["nodes"])
    if estimate > budget:
        blockers.append("Plan exceeds workflow budget")
    if conflicts:
        blockers.append("Resolve overlapping write paths")
    check(
        not ceiling or budget <= ceiling,
        "Workflow budget exceeds project ceiling",
    )
    graph["head"] = _head(root)
    scope = {k: v for k, v in doc.items() if k != "studio"}
    scope["policy"] = {
        key: config.get(key) for key in ("permissions", "checks", "github")
    }
    return {
        "graph": graph,
        "simulation": fingerprint([str(root), scope, graph]),
        "budget": budget,
        "blockers": blockers,
        "conflicts": conflicts,
        "waves": waves,
        "estimate": estimate,
        "withRetries": sum(n["tokens"] * n["attempts"] for n in graph["nodes"]),
    }
