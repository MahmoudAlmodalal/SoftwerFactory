"""Suggest questions and catalog entries without activating external code."""

import json
import re
from pathlib import Path

DEFAULTS = json.loads(Path(__file__).with_name("interview.json").read_text(encoding="utf8"))
BASE = DEFAULTS["BASE"]
CONDITIONAL = DEFAULTS["CONDITIONAL"]
RULES = DEFAULTS["RULES"]
SPECIFIC = DEFAULTS["SPECIFIC"]
ENGLISH = DEFAULTS["ENGLISH"]
FOLLOW = DEFAULTS["FOLLOW"]
PLAIN_LANGUAGE = DEFAULTS["PLAIN_LANGUAGE"]
TECHNICAL = DEFAULTS["TECHNICAL"]
FAILURE_TESTS = DEFAULTS["FAILURE_TESTS"]


def unresolved(value):
    return not value or str(value).strip().lower() in (
        "",
        "unknown",
        "undecided",
        "لم أحدد بعد",
        "غير محدد",
        "لا أعرف",
    )


def words(value):
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in re.split("[,،\n]", value or "") if v.strip()]


def match(pattern, text):
    return re.search(
        r"(?<![a-z0-9])(?:"
        + "|".join(map(re.escape, pattern.split("|")))
        + r")(?![a-z0-9])",
        text,
        re.IGNORECASE,
    )


def compare_technology(a):
    platforms = set()
    unsupported = []
    for value in words(a.get("platforms")):
        if value.lower() in ("web", "website", "ويب", "موقع"):
            platforms.add("web")
        elif value.lower() in ("mobile", "android", "ios", "جوال", "موبايل", "أندرويد"):
            platforms.add("mobile")
        else:
            unsupported.append(value)

    result = {
        "platforms": sorted(platforms),
        "unsupported": unsupported,
        "research_query": None,
        "recommendation": None,
        "alternatives": [],
    }
    if a.get("research") == "allowed" and platforms:
        result["research_query"] = (
            " ".join(sorted(platforms)) + " app hosting cost and maintenance comparison"
        )
    if not platforms or a.get("budget") not in ("low", "standard"):
        return result

    english = a.get("conversation_language") == "en"
    if "mobile" in platforms:
        options = [
            (
                "Flutter",
                "One build team",
                "Test plugins on each platform",
                "فريق تطوير واحد",
                "فحص الإضافات على كل منصة",
            ),
            (
                "Expo + React Native",
                "Allow for build services",
                "Managed builds reduce release work",
                "خصص تكلفة لخدمات البناء",
                "البناء المُدار يخفف عمل الإصدارات",
            ),
            (
                "Kotlin / Swift" + (" + React" if "web" in platforms else ""),
                "Separate platform teams",
                "Maintain separate releases",
                "فريق لكل منصة",
                "صيانة إصدارات مستقلة",
            ),
        ]
    else:
        options = [
            (
                "Django + SQLite",
                "One small server",
                "Manage backups and check concurrent writes",
                "خادم صغير واحد",
                "إدارة النسخ الاحتياطي واختبار الكتابة المتزامنة",
            ),
            (
                "Django + managed PostgreSQL",
                "Recurring database fee",
                "Provider handles database upgrades",
                "رسوم دورية للبيانات",
                "المزوّد يدير ترقيات قاعدة البيانات",
            ),
            (
                "React + FastAPI + PostgreSQL",
                "Separate app and API hosting",
                "Coordinate frontend and API upgrades",
                "استضافة منفصلة للواجهة والخدمة",
                "تنسيق ترقيات الواجهة والخدمة",
            ),
        ]
    choices = [
        {
            "stack": name,
            "cost": cost if english else ar_cost,
            "maintenance": upkeep if english else ar_upkeep,
        }
        for name, cost, upkeep, ar_cost, ar_upkeep in options
    ]
    result["recommendation"] = choices.pop(0 if a["budget"] == "low" else 1)
    result["alternatives"] = choices
    return result


def research_scope(answers):
    """Only fixed public terms. No client text, budget or platform free-form labels."""
    comparison = compare_technology(answers)
    if not comparison["research_query"] or not comparison["recommendation"]:
        raise ValueError("Choose supported platforms, budget and opt in to research")
    choices = [comparison["recommendation"], *comparison["alternatives"]]
    return {"query": comparison["research_query"], "stacks": sorted(c["stack"] for c in choices)}


def research_technology(answers, monthly_budget_cents, policy, actor, provider, lookup):
    """Coordinator-only. The authenticated provider returns comparable USD estimates."""
    from design_gate import fingerprint

    if type(monthly_budget_cents) is not int or monthly_budget_cents < 0:
        raise ValueError("Expected monthly budget in cents")
    scope = research_scope(answers)
    grant = policy.request(actor, "technology-research", provider, fingerprint(scope))
    if not grant["allowed"]:
        raise PermissionError("Authorize the provider and public query first")
    quotes = lookup(scope["query"], tuple(scope["stacks"]))
    if not isinstance(quotes, dict) or set(quotes) != set(scope["stacks"]):
        raise ValueError("Expected all technology alternatives")
    comparison = compare_technology(answers)
    for option in [comparison["recommendation"], *comparison["alternatives"]]:
        row = quotes[option["stack"]]
        if not isinstance(row, dict) or "monthly_cents" not in row:
            raise ValueError("Missing monthly estimate")
        cost, evidence = row["monthly_cents"], row.get("evidence")
        if (cost is not None and (type(cost) is not int or cost < 0)
                or not isinstance(evidence, str)
                or not re.fullmatch(r"[a-zA-Z0-9._+-]{1,128}", evidence)):
            raise ValueError("Invalid technology quote")
        option.update(monthly_cents=cost, evidence=evidence,
                      within_budget=None if cost is None else cost <= monthly_budget_cents)
    return dict(comparison, provider=provider, authorization=grant["reference"])


def analyze(a, entries, signals=None):
    raw = a.get(
        "tags",
        [
            a.get(k, "")
            for k in (
                "goal",
                "platforms",
                "stack",
                "features",
                "services",
                "deployment",
            )
        ],
    )
    text = " ".join(words(raw)).lower()
    text = text.replace("react native", "mobile")
    flags = {name for name, pattern in (RULES | (signals or {})).items() if match(pattern, text)}
    questions = {}
    stack = a.get("stack")
    autonomy = a.get("autonomy")
    if unresolved(stack) and not autonomy:
        questions["conversation_language"] = CONDITIONAL["conversation_language"]
    questions.update(BASE)
    delegated = unresolved(stack) and (
        autonomy == "delegate"
        or (not autonomy and stack in ("undecided", "لم أحدد بعد"))
    )
    if delegated:
        del questions["stack"]
        questions["budget"] = CONDITIONAL["budget"]
    elif unresolved(stack) and not autonomy and a.get("experience") != "technical":
        del questions["stack"]
        if a.get("experience"):
            questions["autonomy"] = CONDITIONAL["autonomy"]
        else:
            questions["experience"] = CONDITIONAL["experience"]
    for tag, (key, q) in FOLLOW.items():
        if tag in flags:
            questions[key] = q
    if a.get("mode") in ("existing", "feature", "repair", "migrate", "review"):
        questions["preserve"] = CONDITIONAL["preserve"]
    if a.get("conversation_language") == "en":
        questions = {key: ENGLISH[key] for key in questions}
    prompts = {"technical": TECHNICAL, "nontechnical": PLAIN_LANGUAGE}.get(a.get("experience"), {})
    for key in prompts.keys() & questions.keys():
        questions[key] = prompts[key][1 if a.get("conversation_language") == "en" else 0]
    categories = {"discovery", "product", "architecture", "testing", "documentation"}
    categories.update(words(a.get("categories")))
    categories.update(
        flags & set(RULES) - {"web", "sensitive", "booking", "education", "shop", "api"}
    )
    if "web" in flags:
        categories.update(["frontend", "design", "accessibility"])
    if flags & {"mobile", "desktop"}:
        categories.add("design")
    if "api" in flags:
        categories.add("backend")
    if "sensitive" in flags or a.get("privacy"):
        categories.add("security")
    if a.get("mode") == "repair":
        categories.update(["debugging", "maintenance"])
    if match("github|git", text):
        categories.add("git")
    if a.get("deployment"):
        categories.add("devops")
    candidates, alternatives, covered = {}, [], set()
    for row in entries:
        key, cat = row["id"], row["category"]
        if key == "agentc" or row["status"] in ("missing", "rejected"):
            continue
        if key in SPECIFIC:
            hit = match(SPECIFIC[key], text)
            if not hit:
                continue
            reason = hit.group()
        elif cat in categories or (key == "playwright-mcp" and "web" in flags):
            if (
                key
                in ("playwright-mcp", "chrome-devtools-mcp", "web-design-guidelines")
                and "web" not in flags
            ):
                continue
            reason = cat
        else:
            continue
        item = {k: row[k] for k in ("id", "kind", "status", "role", "responsibility")}
        item["reason"] = reason
        if row["status"] == "alternative" or row["responsibility"] in candidates:
            alternatives.append(item)
        else:
            candidates[row["responsibility"]] = item
            if row["kind"] == "skill" and row["status"] != "discovered":
                covered.add(cat)
    deferred = [key for key in a.get("deferred", []) if unresolved(a.get(key))]
    return {
        "deferred": deferred,
        "technology": compare_technology(a) if delegated else None,
        "failure_checks": {
            key: {
                "decision": None if unresolved(a.get(key)) else a[key],
                "proposed_test": tests[
                    1 if a.get("conversation_language") == "en" else 0
                ],
            }
            for key, tests in FAILURE_TESTS.items()
            if key in questions
        },
        "questions": {
            k: q
            for k, q in questions.items()
            if unresolved(a.get(k)) and k not in deferred
        },
        "signals": sorted(flags),
        "proposals": list(candidates.values()),
        "alternatives": alternatives,
        "gaps": sorted(categories - covered),
        "activated": [],
    }
