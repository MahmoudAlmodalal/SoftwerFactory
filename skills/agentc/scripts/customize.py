"""Declarative interview and routing extensions. Only derive proposals, never grants."""

import re
from copy import deepcopy

import interview
import managers
import model_catalog
import planning

ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,48}")
ROLES = ("Planner", "Developer", "Reviewer")
LABELS = {
    **interview.BASE,
    **dict(interview.FOLLOW.values()),
    **interview.CONDITIONAL,
}
SECTIONS = {"questions", "rules", "routing", "preferred", "signals"}
# Project-local configuration is versioned with answers, never implicitly
# exported to a personal interview template or used as an execution grant.
PROJECT_FIELDS = {
    "guidedTask": dict,
    "memory": dict,
    "workflow": dict,
    "permissions": dict,
    "agents": dict,
    "elements": dict,
    "board": dict,
    "github": dict,
    "checks": list,
    "prompts": dict,
    "teams": dict,
    "agentOverrides": dict,
}


def check(value, message):
    if not value:
        raise ValueError(message)


def keys(value, allowed):
    check(
        isinstance(value, dict) and not set(value) - allowed,
        "Expected object with fields " + ", ".join(sorted(allowed)),
    )


def strings(value):
    return isinstance(value, list) and all(
        isinstance(s, str) and s.strip() for s in value
    )


def settings(studio):
    keys(studio, SECTIONS | {"template", "exclude"} | set(PROJECT_FIELDS))
    for key, expected in PROJECT_FIELDS.items():
        if key in studio:
            check(isinstance(studio[key], expected), "Invalid Studio field " + key)
    if "permissions" in studio:
        import studio_permissions

        studio_permissions.validate(studio["permissions"])
    if "memory" in studio:
        import studio_memory

        studio_memory.validate(studio["memory"])
    if "checks" in studio:
        import studio_quality

        studio_quality.validate(studio["checks"])
    if "board" in studio:
        import studio_board

        studio_board.validate(studio["board"])
    base = studio.get("template", {})
    if base:
        keys(base, {"name", "version", "settings"})
        check(
            ID.fullmatch(base["name"])
            and type(base["version"]) is int
            and base["version"] > 0,
            "Invalid template",
        )
    inherited = base.get("settings", {})
    keys(inherited, SECTIONS)
    result = {}
    for section in sorted(SECTIONS - {"preferred"}):
        result[section] = {**inherited.get(section, {}), **studio.get(section, {})}
    for key in ("models", "assign"):
        result["routing"][key] = {
            **inherited.get("routing", {}).get(key, {}),
            **studio.get("routing", {}).get(key, {}),
        }
    result["preferred"] = studio.get("preferred", inherited.get("preferred", []))
    return result


def conditions(row, known):
    terms = row.get("when", [])
    check(isinstance(terms, list) and len(terms) <= 32, "Invalid conditions")
    for term in terms:
        keys(term, {"field", "op", "value"})
        check(
            term["field"] in known
            and term["op"] in ("eq", "contains", "set", "neq")
            and (term["op"] == "set" or isinstance(term.get("value"), str)),
            "Invalid condition on " + str(term.get("field")),
        )
    check(
        type(row.get("enabled", True)) is bool and type(row.get("priority", 0)) is int,
        "Invalid priority or toggle",
    )
    return terms


def matches(row, values):
    if not row.get("enabled", True):
        return False
    for term in row.get("when", []):
        raw = values.get(term["field"])
        if raw is None or raw == "" or raw == []:
            return False
        a, b = str(raw).casefold(), str(term.get("value", "")).casefold()
        if not {"eq": a == b, "neq": a != b, "contains": b in a, "set": True}[
            term["op"]
        ]:
            return False
    return True


def ordered(rows):
    return sorted(rows, key=lambda key: (rows[key].get("priority", 100), key))


def derive(source, fields, entries):
    """Keep manual input separate. Evaluate visibility before applying any rules."""
    a = deepcopy(source)
    studio = a.pop("studio")
    config = settings(studio)
    questions, rules = config["questions"], config["rules"]
    known = fields | questions.keys()
    check(len(questions) <= 200 and len(rules) <= 200, "Too many definitions")
    check(
        not set(a) - known - {k for k in a if k.startswith("x_") and ID.fullmatch(k)},
        "Unknown project fields",
    )
    for key, q in questions.items():
        check(
            key in LABELS or (ID.fullmatch(key) and key.startswith("x_")),
            "Custom IDs start with x_",
        )
        keys(q, {"ar", "en", "type", "options", "priority", "enabled", "when"})
        conditions(q, known)
        check(
            all(isinstance(q.get(lang, ""), str) for lang in ("ar", "en")),
            "Invalid question label",
        )
        check(
            any(
                isinstance(q.get(lang), str) and q[lang].strip()
                for lang in ("ar", "en")
            ),
            "Missing label for " + key,
        )
        check(
            q.get("type", "text") in ("choice", "text", "number"),
            "Unknown question type",
        )
        if q.get("type") == "choice":
            check(
                q.get("options")
                and strings(q["options"])
                and len(set(q["options"])) == len(q["options"]),
                "Expected distinct choices for " + key,
            )
    custom = {key for key in questions if key.startswith("x_")}
    pending = set(custom)
    visible = {}
    for key in list(a):
        if key.startswith("x_") and key not in custom:
            a.pop(key)
    while pending:
        ready = {
            k
            for k in pending
            if not any(t["field"] in pending for t in questions[k].get("when", []))
        }
        check(ready, "Circular question conditions")
        for key in ready:
            q = questions[key]
            visible[key] = matches(q, a)
            if not visible[key]:
                a.pop(key, None)
            elif a.get(key) not in (None, ""):
                validate_reply(q, a[key], key)
        pending -= ready
    if "deferred" in a:
        a["deferred"] = [
            k for k in a["deferred"] if not k.startswith("x_") or visible.get(k)
        ]
    signals = config["signals"]
    keys(signals, set(interview.RULES))
    check(
        all(
            isinstance(v, str) and all(t.strip() for t in v.split("|"))
            for v in signals.values()
        ),
        "Invalid signal terms",
    )
    skills = {
        e["id"]
        for e in entries
        if e["kind"] == "skill" and e["status"] not in ("missing", "rejected")
    }
    preferred = list(config["preferred"]) if strings(config["preferred"]) else None
    check(preferred is not None and set(preferred) <= skills, "Unknown preferred skill")
    exclude = studio.get("exclude", [])
    check(strings(exclude), "Expected excluded feature IDs")
    routing = config["routing"]
    manual = a.get("routing", {})
    for layer in (routing, manual):
        keys(
            layer,
            {"models", "inactive_models", "allowed", "assign", "tokens", "unavailable", "scores", "costs"},
        )
        for field in ("models", "inactive_models"):
            keys(layer.get(field, {}), set(managers.subscription.COMMANDS))
            for host, model in layer.get(field, {}).items():
                managers.subscription.command(host, model)
    conditions_input = a.copy()
    assignments = {}
    additions, log = {}, []
    for key in ordered(rules):
        rule = rules[key]
        check(ID.fullmatch(key), "Invalid rule ID")
        keys(
            rule,
            {"when", "enabled", "priority", "feature", "skill", "category", "assign"},
        )
        conditions(rule, known)
        check(
            any(rule.get(x) for x in ("feature", "category", "skill", "assign")),
            "Missing action for " + key,
        )
        if "skill" in rule:
            check(rule["skill"] in skills, "Unknown skill in " + key)
        if "category" in rule:
            check(
                rule["category"] in {e["category"] for e in entries},
                "Unknown category in " + key,
            )
        if "feature" in rule:
            f = rule["feature"]
            keys(
                f,
                {
                    "id",
                    "title",
                    "acceptance",
                    "epic",
                    "depends",
                    "skills",
                    "allowed_paths",
                    "views",
                    "deferred",
                },
            )
            check(ID.fullmatch(f["id"]), "Invalid feature ID")
            check(strings(f.get("depends", [])), "Expected dependency IDs")
            planning.schedule({"features": [dict(f, depends=[])]})
        keys(rule.get("assign", {}), set(ROLES))
        check(
            set(rule.get("assign", {}).values()) <= set(managers.TOOLS), "Unknown agent"
        )
        if not matches(rule, conditions_input):
            continue
        log.append(
            {
                "id": key,
                "when": rule.get("when", []),
                "actions": {
                    k: rule[k]
                    for k in ("feature", "skill", "category", "assign")
                    if k in rule
                },
            }
        )
        if "category" in rule:
            a["categories"] = sorted(
                set(interview.words(a.get("categories"))) | {rule["category"]}
            )
        if "skill" in rule:
            preferred.append(rule["skill"])
        if "feature" in rule and f["id"] not in exclude:
            additions.setdefault(f["id"], f)
        for role, host in rule.get("assign", {}).items():
            assignments.setdefault(role, host)
    prefs = {**routing, **manual}
    allowed = prefs.get("allowed", managers.TOOLS)
    prefs["models"] = {
        **{k: v for k, v in routing["models"].items() if k in allowed},
        **manual.get("models", {}),
    }
    prefs["assign"] = {
        **routing["assign"],
        **assignments,
        **studio.get("routing", {}).get("assign", {}),
        **manual.get("assign", {}),
    }
    a["routing"] = prefs
    protected = []
    if additions:
        raw = a.get("features") or a.get("goal") or []
        manual_features = [raw] if isinstance(raw, str) else raw
        manual_ids = {f.get("id") for f in manual_features if isinstance(f, dict)}
        protected = sorted(manual_ids.intersection(additions))
        a["features"] = [
            *manual_features,
            *(v for k, v in additions.items() if k not in manual_ids),
        ]
    info = {
        "template": {
            k: v for k, v in studio.get("template", {}).items() if k != "settings"
        },
        "matches": log,
        "manual": protected,
        "generated": [k for k in additions if k not in protected],
        "preferred": list(dict.fromkeys(preferred)),
        "visible": visible,
        "requirements": {
            k: {"question": questions[k], "answer": a.get(k)}
            for k in sorted(custom)
            if visible[k]
        },
    }
    return a, config, info


def validate_reply(q, value, key):
    if q.get("type") == "choice":
        check(value in q["options"], "Invalid choice for " + key)
    elif q.get("type") == "number":
        check(
            re.fullmatch(r"-?\d+(\.\d+)?", str(value)), "Expected a number for " + key
        )
    else:
        check(isinstance(value, str), "Expected text for " + key)


def finish(plan, config, info, entries):
    a = plan["answers"]
    lang = "en" if a.get("conversation_language") == "en" else "ar"
    rows, prompts = config["questions"], plan["questions"]
    for key, row in rows.items():
        if not matches(row, a):
            prompts.pop(key, None)
        elif key in prompts or (
            key.startswith("x_")
            and interview.unresolved(a.get(key))
            and key not in plan["deferred"]
        ):
            prompts[key] = row.get(lang) or row.get("ar") or row["en"]
    plan["questions"] = {
        k: prompts[k]
        for k in sorted(prompts, key=lambda k: rows.get(k, {}).get("priority", 100))
    }
    for key in reversed(info["preferred"]):
        entry = next(e for e in entries if e["id"] == key)
        candidate = {
            k: entry[k] for k in ("id", "kind", "status", "role", "responsibility")
        }
        candidate["reason"] = "studio"
        plan["alternatives"] = [e for e in plan["alternatives"] if e["id"] != key]
        keep = []
        for e in plan["proposals"]:
            if e["id"] != key:
                (
                    plan["alternatives"]
                    if e["responsibility"] == entry["responsibility"]
                    else keep
                ).append(e)
        plan["proposals"] = [candidate, *keep]
    plan["studio"] = info


def overlay_agent(base, layer):
    """A model inherits only while the effective host remains unchanged."""
    effective = {**base, **layer}
    if effective.get("host") != base.get("host") and "model" not in layer:
        effective.pop("model", None)
    return effective


def validate_models(plan, home, studio):
    prefs = plan["answers"].get("routing", {})
    check(isinstance(prefs, dict) and isinstance(prefs.get("models", {}), dict), "Invalid routing models")
    for host, model in prefs.get("models", {}).items():
        model_catalog.validate_model(host, model, home)

    def validate_agent(agent):
        host, model = agent.get("host"), agent.get("model")
        if host or model:
            model_catalog.validate_model(host, model if model != "" else None, home)

    agents = studio.get("agents", {})
    overrides = studio.get("agentOverrides", {})
    profiles = {}
    for key in agents.keys() | overrides.keys():
        agent, override = agents.get(key, {}), overrides.get(key, {})
        check(isinstance(agent, dict) and isinstance(override, dict), "Invalid agent")
        profiles[key] = overlay_agent(agent, override)
        validate_agent(profiles[key])

    graphs = [studio.get("workflow", {})]
    while graphs:
        for node in graphs.pop().get("nodes", []):
            check(isinstance(node, dict), "Invalid workflow node")
            if node.get("kind") == "group" and isinstance(node.get("graph"), dict):
                graphs.append(node["graph"])
            if node.get("kind") in ("agent", "review"):
                key = node.get("agent", "")
                check(isinstance(key, str), "Invalid agent")
                validate_agent(overlay_agent(profiles.get(key, {}), node))


def team(plan, home):
    prefs = plan["answers"].get("routing", {})
    # Keep stale selections editable in Studio without assigning them work.
    models = prefs.get("models", {})
    if models:
        catalog = model_catalog.catalog(home)
        missing = [h for h, m in models.items() if m not in catalog.get(h, {}).get("models", [])]
        if missing:
            prefs = dict(prefs, unavailable=[*prefs.get("unavailable", []), *missing])
    if "studio" not in plan:
        return managers.team(plan, prefs, home)
    base = managers.team(plan, dict(prefs, assign={}), home)
    assignments = prefs.get("assign", {})
    keys(assignments, {r["role"] for r in base["roles"]})
    check(set(assignments.values()) <= set(managers.TOOLS), "Unknown agent")
    available = {r: h for r, h in assignments.items() if h in base["ranked"]}
    result = managers.team(plan, dict(prefs, assign=available), home)
    plan["studio"]["fallbacks"] = [
        {"role": r["role"], "requested": assignments[r["role"]], "suggested": r["tool"]}
        for r in result["roles"]
        if r["role"] in assignments and r["role"] not in available
    ]
    return result
