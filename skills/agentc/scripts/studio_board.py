"""Local planning cards. Only pinned workflows may dispatch under coordinator policy."""

import json
import re
from copy import deepcopy
from uuid import uuid4

from customize import ID, check, keys, strings
from design_gate import fingerprint
from policy import Policy
from studio_github import GitHub
from studio_permissions import authorize

LEVELS = ("project", "epic", "feature", "task", "subtask")


def _index(rows):
    check(isinstance(rows, list), "Expected a list")
    index = {}
    for row in rows:
        key = row.get("id") if isinstance(row, dict) else None
        check(
            isinstance(key, str) and ID.fullmatch(key) and key not in index,
            "Invalid or repeated board ID",
        )
        index[key] = row
    return index


def validate(board):
    keys(board, {"columns", "cards", "levels", "lastMoved"})
    if "lastMoved" in board:
        check(
            isinstance(board["lastMoved"], str) and ID.fullmatch(board["lastMoved"]),
            "Invalid moved card ID",
        )
    check(
        strings(board.get("levels", []))
        and set(board.get("levels", [])) <= set(LEVELS),
        "Invalid sync levels",
    )
    columns = _index(board.get("columns"))
    cards = _index(board.get("cards"))
    check(columns, "Provide at least one column")
    for row in columns.values():
        keys(row, {"id", "title", "local", "github", "status"})
        check(
            isinstance(row.get("title", ""), str)
            and isinstance(row.get("status", ""), str)
            and all(
                row.get(source, "") in ("", "preview", "auto")
                for source in ("local", "github")
            ),
            "Invalid column or transition",
        )
    issues = set()
    for card in cards.values():
        keys(
            card,
            {
                "id",
                "title",
                "description",
                "level",
                "column",
                "parent",
                "tasks",
                "issue",
                "state",
                "base",
                "item",
                "pr",
            },
        )
        for key in ("issue", "pr"):
            if key in card:
                check(
                    type(card[key]) is int and card[key] > 0,
                    "Invalid issue or pull request number",
                )
        if "issue" in card:
            check(card["issue"] not in issues, "Each GitHub issue can bind to one card")
            issues.add(card["issue"])
        check(isinstance(card.get("item", ""), str), "Invalid project item")
        check(
            card.get("state", "open") in ("open", "closed")
            and isinstance(card.get("base", {}), dict),
            "Invalid issue state",
        )
        check(
            strings([card.get("title")])
            and isinstance(card.get("description", ""), str)
            and strings(card.get("tasks", []))
            and card.get("level") in LEVELS
            and card.get("column") in columns,
            "Invalid card",
        )
        if card.get("parent"):
            parent = cards.get(card["parent"])
            check(
                parent and parent.get("level") in LEVELS[: LEVELS.index(card["level"])],
                "Parent must be above child in board hierarchy",
            )


def _move(board, card, column, source):
    if card["column"] == column:
        return ""
    destination = next((c for c in board["columns"] if c["id"] == column), None)
    check(destination, "Unknown column")
    card["column"] = column
    return destination.get(source, "")


def _preview(board, card, backlog):
    children = {}
    for item in board["cards"]:
        children.setdefault(item.get("parent"), []).append(item)
    selected = set()
    pending = [card]
    while pending:
        item = pending.pop()
        if item["id"] in children:
            pending.extend(children[item["id"]])
        else:
            selected.update(item.get("tasks", []))
    check(selected, "Link the leaf cards to planned tasks first")
    required = selected.copy()
    for task in reversed(backlog):
        if task["id"] in required:
            required.update(task["depends"])
    tasks = [t for t in backlog if t["id"] in required]
    check(len(tasks) == len(required), "Task reference missing from current plan")
    kinds = {"Planner": "approval", "Developer": "agent", "Reviewer": "review"}
    nodes = []
    for t in tasks:
        node = {
            "id": t["id"],
            "kind": kinds[t["role"]],
            "title": t["objective"],
            "tokens": t["token_ceiling"] or 0,
        }
        if node["kind"] == "agent":
            node.update(
                host=t["tool"] or "",
                model=t.get("model", ""),
                skills=t.get("skills", []),
                prompt=t["objective"] + "".join(
                    "\n" + field + ": " + json.dumps(t[field], ensure_ascii=False)
                    for field in ("acceptance", "constraints") if t.get(field)
                ),
                paths=t["allowed_paths"],
            )
        nodes.append(node)
    edges = [
        {"source": d, "target": t["id"], "on": "success"}
        for t in tasks
        for d in t["depends"]
    ]
    return {
        "workflow": {"nodes": nodes, "edges": edges},
        "dependencies": sorted(required - selected),
        "tokens": sum(n["tokens"] for n in nodes)
        if all(n["tokens"] for n in nodes)
        else None,
        "blockers": {t["id"]: t["blockers"] for t in tasks if t["blockers"]},
    }


def _prepare(root, home, board, card, work):
    """Build a proposal only. A move never grants new access to files."""
    from studio_guided import _environment, _selectable
    from studio_simulation import _head
    from subscription import COMMANDS

    team = work["team"]
    linked = card.get("tasks") or any(c.get("parent") == card["id"] for c in board["cards"])
    if linked:
        result = _preview(board, card, work["backlog"]["tasks"])
    else:
        prompt = "\n".join(filter(None, [card["title"], card.get("description")]))
        node = {
            "id": "card-" + card["id"],
            "kind": "agent",
            "title": card["title"],
            "prompt": prompt,
            "paths": [],
            "tokens": 0,
        }
        result = {
            "workflow": {"nodes": [node], "edges": []},
            "dependencies": [],
            "blockers": {},
        }
    hosts = [h for h in team["ranked"] if h in COMMANDS]
    default = next((r["tool"] for r in team["roles"] if r["role"] == "Developer"), None)
    nodes = result["workflow"]["nodes"]
    for node in nodes:
        if node["kind"] != "agent":
            continue
        if not node.get("host"):
            host = default if default in hosts else next(iter(hosts), "")
            node.update(host=host, model=team["models"].get(host, ""))
        if not node["tokens"]:
            node["tokens"] = min(team["token_limit"] or 4000, 4000)
        if not node["paths"] and not linked:
            # Only exact project-relative filenames in the objective, not
            # filenames extracted from directories, URLs or absolute paths.
            names = re.split(r"[\s,،;:()`]+", node["prompt"])
            node["paths"] = list(
                dict.fromkeys(
                    p
                    for p in names[:100]
                    if 0 < len(p) < 256 and "." in p and _selectable(root, p)
                )
            )
    result["tokens"] = sum(n["tokens"] for n in nodes)
    head = _head(root)
    result["environment"] = {
        host: _environment(root, home, host, head)
        for host in sorted({n["host"] for n in nodes if n.get("host") in hosts})
    }
    return result


def _binding(root, home, data, card):
    studio = data["saved"]["studio"]
    config = {k: v for k, v in studio.items() if k != "board"}
    board = data["board"]
    scope = [config, board["columns"], board.get("levels", []), card]
    vault = Policy(home / ".config/agentc/coordinator", root).vault
    return vault / ("board-link-" + fingerprint(card["id"])), fingerprint(scope)


def _transition(root, home, data, result):
    if result.get("trigger") != "auto":
        return result
    result["trigger"] = "preview"
    studio = data.get("saved", {}).get("studio", {})
    original = data["board"]
    if any(c.get("parent") == data["id"] for c in original["cards"]):
        return dict(result, reason="parent")
    if not studio.get("workflow"):
        return dict(result, reason="no_workflow")
    if studio.get("board") != original:
        return dict(result, reason="unsaved_board")
    card = _index(original["cards"])[data["id"]]
    path, digest = _binding(root, home, data, card)
    if not path.is_file() or path.read_text() != digest:
        return dict(result, reason="not_linked")
    import studio_run
    import studio_simulation

    preview = studio_simulation.preview(root, home, data["saved"])
    if preview["blockers"]:
        return dict(result, reason="blocked", blockers=preview["blockers"])
    # Claim before dispatch. A lost response must not spend another budget.
    destination = _index(result["board"]["cards"])[card["id"]]["column"]
    # Both sources share the claim, even when the first response was lost.
    transition = [card["id"], card["column"], destination, studio["workflow"]]
    marker = path.parent / ("board-dispatch-" + fingerprint(transition))
    before = studio_run.request(root, home, "run.list", {})
    try:
        marker.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        return dict(result, trigger="", duplicate=True)
    try:
        run = studio_run.request(
            root, home, "run.start", {"simulation": preview["simulation"]}
        )
    except ValueError:
        # The coordinator records a run before launching workers. Only a
        # rejection with unchanged history is safe to retry automatically.
        if studio_run.request(root, home, "run.list", {}) == before:
            marker.unlink()
        raise
    return dict(
        result,
        trigger="",
        run={"id": run["id"], "status": run["status"], "approval": run.get("approval")},
    )


def request(root, home, action, data, *, github=None):
    board = deepcopy(data["board"])
    validate(board)
    card = next((c for c in board["cards"] if c["id"] == data.get("id")), None)
    check(card, "Unknown card")
    if action in ("board.pin", "board.unpin"):
        studio = data["saved"].get("studio", {})
        check(
            studio.get("workflow")
            and studio["workflow"] == data.get("workflow")
            and board == studio.get("board"),
            "Save the board and workflow first",
        )
        check(
            not any(c.get("parent") == card["id"] for c in board["cards"]),
            "Choose a leaf card",
        )
        path, digest = _binding(root, home, data, card)
        if action == "board.pin":
            path.write_text(digest)
        else:
            path.unlink(missing_ok=True)
        return {"pinned": action == "board.pin"}
    if action in ("board.sync", "board.apply"):
        result = _sync(root, home, board, card, data, action, github)
        return _transition(root, home, data, result)
    if action == "board.move":
        result = {
            "board": board,
            "trigger": _move(board, card, data["column"], "local"),
        }
        return _transition(root, home, data, result)
    if action in ("board.preview", "board.prepare"):
        from studio_api import Workspace

        plan = Workspace(root, home).plan(data["doc"])
        if action == "board.prepare":
            return _prepare(root, home, board, card, plan["phase2"])
        return _preview(board, card, plan["phase2"]["backlog"]["tasks"])
    parents = {c.get("parent") for c in board["cards"]}
    check(card["id"] not in parents, "Choose a leaf card")
    if action == "board.split":
        titles = data["titles"]
        check(
            strings(titles) and 2 <= len(titles) <= 50 and card["level"] != LEVELS[-1],
            "Choose a splittable card and enter 2–50 titles",
        )
        tasks = list(dict.fromkeys(card.pop("tasks", [])))
        for i, title in enumerate(titles):
            board["cards"].append(
                {
                    "id": "c" + uuid4().hex,
                    "level": LEVELS[LEVELS.index(card["level"]) + 1],
                    "parent": card["id"],
                    "title": title,
                    "column": card["column"],
                    "tasks": tasks[i :: len(titles)],
                }
            )
        return {"board": board}
    if action == "board.merge":
        other = _index(board["cards"]).get(data["other"])
        check(
            other
            and other != card
            and other["id"] not in parents
            and other.get("parent") == card.get("parent")
            and other["level"] == card["level"]
            and not other.get("issue")
            and not other.get("pr"),
            "Choose an unbound sibling",
        )
        card["tasks"] = list(
            dict.fromkeys(card.get("tasks", []) + other.get("tasks", []))
        )
        card["title"] += " / " + other["title"]
        board["cards"].remove(other)
        return {"board": board}
    raise ValueError("Unknown board action")


PROJECT = """query ($item: ID!) {
  node(id:$item) { ... on ProjectV2Item {
    content { ... on Issue { id } }
    project { id field(name:"Status") { ... on ProjectV2SingleSelectField { id options { id name } } } }
    fieldValueByName(name:"Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
  } }
}"""

CHANGE = """mutation ($project:ID!, $item:ID!, $field:ID!, $option:String!) {
  updateProjectV2ItemFieldValue(input:{projectId:$project, itemId:$item, fieldId:$field,
    value:{singleSelectOptionId:$option}}) { projectV2Item { id } }
}"""


def _fields(issue, card):
    values = {"title": issue["title"], "state": issue["state"]}
    if "description" in card:
        values["description"] = issue.get("body") or ""
    return values


def _review(api, card, scope, columns):
    issue = api.api(f"issues/{card['issue']}")
    check(
        issue["number"] == card["issue"] and "pull_request" not in issue,
        "Issue binding changed",
    )
    local = {"title": card["title"], "state": card.get("state", "open")}
    remote = _fields(issue, card)
    if "description" in card:
        local["description"] = card["description"]
    extra = {}
    if card.get("pr"):
        pr = api.api(f"pulls/{card['pr']}")
        check(pr["number"] == card["pr"], "PR binding changed")
        extra["pr"] = "merged" if pr.get("merged") else pr["state"]
    if card.get("item"):
        item = api.graphql(PROJECT, {"item": card["item"]})["node"]
        check(
            item["content"]["id"] == issue["node_id"],
            "Project item does not match issue",
        )
        field = item["project"]["field"]
        statuses = {c["status"]: c["id"] for c in columns if c.get("status")}
        check(
            len(statuses) == sum(bool(c.get("status")) for c in columns),
            "Ambiguous status mapping",
        )
        current = (item["fieldValueByName"] or {}).get("name")
        options = {
            statuses[o["name"]]: o["id"]
            for o in field["options"]
            if o["name"] in statuses
        }
        check(
            current in statuses and card["column"] in options,
            "Map both GitHub statuses first",
        )
        local["column"] = card["column"]
        remote["column"] = statuses[current]
        extra.update(project=item["project"]["id"], field=field["id"], options=options)
    base = card.get("base", {})
    previous = base["values"] if base.get("scope") == scope else {}
    conflicts = [
        k
        for k, v in local.items()
        if v != remote[k] and previous.get(k) not in (v, remote[k])
    ]
    return dict(
        scope=scope,
        local=local,
        remote=remote,
        previous=previous,
        conflicts=conflicts,
        node=issue["node_id"],
        **extra,
    )


def _sync(root, home, board, card, data, action, github):
    studio = data["saved"].get("studio", {})
    config = studio.get("github", {})
    check(
        config.get("enabled") is True and studio.get("board") == board,
        "Enable GitHub and save the board first",
    )
    check(
        card["level"] in board.get("levels", []) and card.get("issue"),
        "Select this sync level and bind an issue",
    )
    api = github or GitHub(config["repo"])
    scope = {
        "repo": config["repo"],
        "issue": card["issue"],
        "item": card.get("item"),
        "pr": card.get("pr"),
    }
    applying = action == "board.apply"
    proposed = data.get("review") if applying else None
    choices = data.get("choices", {})
    digest = fingerprint([scope, board, card["id"], proposed, choices])
    target = f"{scope['repo']} #{scope['issue']} · {card['id']}"
    decision = authorize(
        root,
        home,
        operation="github.board.write" if applying else "github.board.read",
        target=target,
        effects=[{"operation": "github.board.read", "target": target}]
        if applying
        else [],
        revision=digest,
        run=digest,
        project=studio.get("permissions"),
    )
    if not decision["allowed"]:
        return {"approval": decision}
    review = _review(api, card, scope, board["columns"])
    if not applying:
        return {"review": review}
    check(proposed == review, "GitHub changed. Review again")
    remote = review["remote"]
    merged = remote.copy()
    for k, value in review["local"].items():
        if k in review["conflicts"]:
            check(choices.get(k) in ("local", "remote"), "Resolve each conflict")
            if choices[k] == "remote":
                continue
        elif value == review["previous"].get(k):
            continue
        merged[k] = value
    updates = {k: v for k, v in merged.items() if k != "column" and remote[k] != v}
    if updates:
        if "description" in updates:
            check(
                all(
                    "<!-- agentc" not in item["description"].lower()
                    for item in (remote, merged)
                ),
                "Edit tracker-managed descriptions through the tracker",
            )
            updates["body"] = updates.pop("description")
        updated = _fields(api.api(f"issues/{card['issue']}", "PATCH", updates), card)
        check(
            all(updated[k] == v for k, v in merged.items() if k != "column"),
            "GitHub changed. Review again",
        )
    trigger = ""
    if "column" in merged:
        if merged["column"] != remote["column"]:
            changed = api.graphql(
                CHANGE,
                {
                    "project": review["project"],
                    "item": card["item"],
                    "field": review["field"],
                    "option": review["options"][merged["column"]],
                },
            )
            check(
                changed["updateProjectV2ItemFieldValue"]["projectV2Item"]["id"]
                == card["item"],
                "Project update failed",
            )
        trigger = _move(board, card, merged["column"], "github")
    card.update(title=merged["title"], state=merged["state"])
    if "description" in merged:
        card["description"] = merged["description"]
    card["base"] = {"scope": scope, "values": merged}
    return {"board": board, "trigger": trigger}
