"""Read-only routing proposals. The resolver and coordinator still enforce all grants."""

import re

import interview
import subscription

MODES = ("economy", "balanced", "quality", "custom", "local")
# Text and paths are hints for relevance only. Neither can name an executable or grant.
HINTS = {
    "ui": "ui|ux|frontend|form|page|dashboard|cart|catalog|booking|checkout|tasks|contacts|expenses|واجهة|نموذج|صفحة|لوحة|سلة",
    "sensitive": "booking|contacts|checkout|students|teachers|invoices|login|password|permissions|authentication|identity|privacy|credentials|بيانات شخصية|تسجيل|خصوصية|كلمة المرور",
    "database": "sql|schema|migrations|migration|db|tables|storage|بيانات|جداول|تخزين",
    "integration": "integration|e2e|end-to-end|user journey|رحلة المستخدم|ربط الميزات",
    "testing": "playwright|browser|متصفح",
    "performance": "performance|lighthouse|أداء",
    "documentation": "readme|docs|documentation|توثيق",
    "git": "git|github|pull request|مستودع",
    "devops": "deploy|deployment|vercel|نشر",
    "debugging": "bug|fix|إصلاح|عطل",
    "research": "research|context7|بحث تقني",
}
ROLES = {
    "ui": ("Designer", "Accessibility reviewer", "Frontend engineer"),
    "sensitive": ("Security reviewer",),
    "database": ("Database engineer",),
    "backend": ("Backend engineer",),
    "api": ("Backend engineer",),
    "mobile": ("Mobile engineer",),
    "desktop": ("Desktop engineer",),
    "integration": ("Architect", "QA engineer", "Technical writer"),
    "testing": ("QA engineer",),
    "performance": ("Performance engineer",),
    "documentation": ("Technical writer",),
    "git": ("Reviewer",),
    "devops": ("Release engineer",),
    "debugging": ("Debug engineer",),
    "research": ("Researcher",),
    "automation": ("Automation engineer",),
    "cloud": ("Cloud engineer",),
    "gaming": ("Game developer",),
    "embedded": ("Firmware engineer",),
    "blockchain": ("Contract developer",),
    "ai-ml": ("ML engineer",),
    "data-engineering": ("Data engineer",),
}
SERVER_NEEDS = {
    "playwright-mcp": {"ui", "integration", "testing"},
    "chrome-devtools-mcp": {"performance"},
    "github-mcp-server": {"git"},
    "supabase-mcp": {"database"},
    "context7": {"documentation", "research"},
}


def _signals(feature):
    paths = feature.get("allowed_paths", [])
    text = " ".join([feature["id"], feature["title"], *paths]).replace("_", " ")
    needs = {name for name, pattern in interview.RULES.items() if interview.match(pattern, text)}
    needs.update(name for name, pattern in HINTS.items() if interview.match(pattern, text))
    if "api" in needs and "واجهة البرمجة" in text:
        needs.discard("ui")
    if "web" in needs or any(p.endswith((".html", ".tsx", ".jsx", ".css", ".vue")) for p in paths):
        needs.add("ui")
    return needs


def _routing(proposal, count, mode, diagnostics):
    """Restrict the prepared team. Scores and costs are operator preferences, not prices."""
    team = proposal["phase2"]["team"]
    prefs = proposal["answers"].get("routing", {})
    scores, costs = prefs.get("scores", {}), prefs.get("costs", {})
    limit = team.get("token_limit") or 6000 * count
    if limit < 3 * count:
        raise ValueError("Token budget cannot cover planning, development and review")
    tokens = min(limit, 3000 * count) if mode == "economy" else limit
    pool = []
    for host in team["ranked"]:
        if mode == "local":
            break
        if host not in subscription.COMMANDS:
            diagnostics.append({"kind": "team", "id": host, "status": "unsupported-host"})
            continue
        # Invalid/missing host-specific models stay blocked, including in a fallback.
        try:
            subscription.command(host, team["models"].get(host))
        except ValueError:
            diagnostics.append({"kind": "team", "id": host, "status": "invalid-model"})
            continue
        pool.append(host)

    def rank(host):
        quality, cost = -scores.get(host, 0), costs.get(host, float("inf"))
        return (cost, quality) if mode == "economy" else (quality, cost)

    if mode in ("economy", "quality"):
        pool.sort(key=rank)
    models = {h: team["models"][h] for h in pool if h in team["models"]}
    assign = {}
    if pool:
        assign = {role: h for role, h in prefs.get("assign", {}).items() if h in pool}
        developer = assign.setdefault("Developer", pool[0])
        assign.setdefault("Planner", pool[0])
        assign.setdefault("Reviewer", next((h for h in pool if h != developer), developer))
    else:
        diagnostics.append({"kind": "team", "id": "Developer",
                            "status": "local-only" if mode == "local" else "no-host"})
    routing = {"allowed": pool, "models": models, "assign": assign, "tokens": tokens}
    for key in ("scores", "costs"):
        if key in prefs:
            routing[key] = {host: prefs[key][host] for host in pool if host in prefs[key]}
    return (
        {"ranked": pool, "assign": assign, "models": models, "tokens": tokens,
         "blocked": not pool, "routing": routing, "execution": "proposal-only"},
        {"limit": limit, "allocated": tokens, "reserve": limit - tokens},
    )


def select(features, proposal, mode="balanced"):
    """Choose from agentc.prepare output only. Never install, call, or authorize tools."""
    if mode not in MODES or not features or len({f["id"] for f in features}) != len(features):
        raise ValueError("Expected a supported mode and distinct features")
    diagnostics = []
    team, budget = _routing(proposal, len(features), mode, diagnostics)
    work = proposal["phase2"]
    resolution = work["skills"]
    activated = set(resolution["activated"])
    catalog = {item["id"]: item for item in proposal["proposals"]}
    skills = {}
    installable = {}
    # resolver.resolve has already compared alternatives for the same responsibility.
    # Never use a runner-up that wasn't selected and locked by the resolver.
    for row in resolution["matches"]:
        name = row["id"]
        item = catalog.get(name)
        if not item or item["kind"] != "skill":
            continue
        status = row["status"]
        if status == "eligible" and re.fullmatch("[0-9a-f]{64}", row.get("sha256", "")):
            if row.get("installation") == "active" and name in activated:
                skills[name] = item["role"]
                continue
            if "installation" not in row:
                installable[name] = item["role"]
            status = row.get("installation", "install-required")
        elif status == "eligible":
            status = "missing-pin"
        diagnostics.append({"kind": "skill", "id": name, "status": status})

    servers = {}
    for row in work["mcp"]["servers"]:
        key, server = row["id"], row["server"]
        if catalog.get(key, {}).get("kind") != "MCP" or key not in SERVER_NEEDS:
            continue
        diagnostics.append({"kind": "mcp", "id": server, "status": row["status"]})
        if mode != "local" and row["status"] not in ("disabled", "missing-credentials"):
            servers[server] = SERVER_NEEDS[key]

    assignments = {}
    requested = set()
    for feature in features:
        needs = _signals(feature)
        roles = {"Developer", "Test engineer"}
        for need in needs:
            roles.update(ROLES.get(need, ()))
        selected = [name for name, role in skills.items() if role in roles]
        requested.update(name for name, role in installable.items() if role in roles)
        mcp = [server for server, hints in servers.items() if hints & needs]
        reasons = [f"{name} · مهارة مفعلة لدور {skills[name]}" for name in selected]
        reasons.extend(f"{name} · اقتراح يحتاج فحص الاتصال والتفويض" for name in mcp)
        assignments[feature["id"]] = {
            "roles": sorted(roles), "skills": selected, "mcp": mcp, "reasons": reasons,
        }
    return {"mode": mode, "assignments": assignments, "team": team, "budget": budget,
            "diagnostics": diagnostics, "installable": sorted(requested)}
