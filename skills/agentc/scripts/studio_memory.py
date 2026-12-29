"""Explicit decisions retained in a project, outside reusable definitions."""

from customize import ID, check, keys, strings


def validate(memory):
    keys(memory, {"summary", "decisions"})
    check(
        isinstance(memory.get("summary", ""), str)
        and len(memory.get("summary", "")) <= 8192,
        "Invalid summary",
    )
    rows = memory.get("decisions", [])
    check(isinstance(rows, list) and len(rows) <= 128, "Invalid decisions")
    ids = set()
    for item in rows:
        keys(item, {"id", "text", "targets"})
        key = item.get("id")
        check(
            isinstance(key, str) and ID.fullmatch(key) and key not in ids,
            "Invalid decision ID",
        )
        ids.add(key)
        check(
            strings([item.get("text")]) and len(item["text"]) <= 4096,
            "Invalid decision text",
        )
        targets = item.get("targets")
        check(
            strings(targets) and targets and len(set(targets)) == len(targets),
            "Choose distinct recipients",
        )


def apply(memory, node):
    validate(memory)
    if node["kind"] != "agent" or not node.get("prompt"):
        return node

    def addressed(agent):
        decisions = [
            item["text"]
            for item in memory.get("decisions", [])
            if agent in item["targets"]
        ]
        if not decisions:
            return node["prompt"]
        return node["prompt"] + "\n\nProject decisions\n" + "\n".join(decisions)

    return {
        **node,
        "prompt": addressed(node.get("agent") or node["id"]),
        "alternatives": [
            {**route, "prompt": addressed(route["agent"])}
            for route in node.get("alternatives", [])
        ],
    }
