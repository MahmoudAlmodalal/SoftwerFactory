"""Suggest questions and catalog entries without activating external code."""

import re

BASE = {
    "mode": "مشروع جديد، قائم، إضافة، إصلاح، ترحيل أو مراجعة؟",
    "name": "شو اسم المشروع؟",
    "goal": "شو النتيجة اللي بدك توصلها؟",
    "users": "مين رح يستخدم المنتج وشو دور كل فئة؟",
    "platforms": "ويب، جوال، سطح مكتب، خدمة، أو منصة ثانية؟",
    "stack": "شو التقنيات المطلوبة؟ ممكن تفوّض الاختيار.",
    "languages": "شو لغات الواجهة واتجاه النص؟",
    "constraints": "شو قيود الوقت والتكلفة والصلاحيات؟",
    "acceptance": "شو السيناريو اللي لازم ينجح حتى تقبل المنتج؟",
}

# Terms are hints. A known incompatible framework must never be inferred
# from a generic domain such as web, mobile or database.
RULES = {
    "web": "web|website|ويب|موقع|react|next.js|nextjs|vue|angular|رياكت",
    "mobile": "mobile|جوال|موبايل|android|ios|أندرويد|flutter|expo|react native",
    "database": "database|sqlite|mysql|postgres|postgresql|supabase|قاعدة بيانات|قواعد بيانات|mongodb",
    "api": "api|rest|graphql|واجهات برمجية",
    "sensitive": "medical|health|عيادة|عيادات|مرضى|طبية|payment|payments|دفع|auth|تسجيل الدخول|صلاحيات",
    "booking": "booking|appointments|حجز|حجوزات|مواعيد",
    "education": "exam|exams|امتحان|امتحانات|تعليمية",
    "shop": "متجر|متاجر|shop|ecommerce",
    "desktop": "desktop|سطح المكتب|tauri|electron",
    "gaming": "godot|unity|game|لعبة|ألعاب",
    "embedded": "iot|esp32|embedded|أجهزة مدمجة",
    "ai-ml": "ai|llm|rag|ذكاء اصطناعي|hugging face",
    "blockchain": "solidity|blockchain|بلوكتشين",
    "automation": "automation|أتمتة|بوت",
    "backend": "backend|django|جانغو|fastapi|laravel|spring|nestjs|خلفية",
    "data-engineering": "dbt|etl|تحليل بيانات",
    "cloud": "terraform|aws|azure|سحابة",
}
SPECIFIC = {
    "react-best-practices": "react|react.js|next.js|nextjs|رياكت",
    "django-package-per-layer": "django|جانغو|جانجو",
    "expo-native-ui": "expo",
    "tauri-skills": "tauri",
    "supabase-postgres-best-practices": "postgres|postgresql|supabase",
    "hf-cli": "hugging face|huggingface",
    "adding-dbt-unit-test": "dbt",
    "agent-skill-godot": "godot",
    "esp32-firmware-engineer-skill": "esp32",
    "agentic-solidity-foundry-skill": "solidity|foundry",
    "automate": "codex automations",
    "deploy-with-vercel": "vercel",
    "terraform-style-guide": "terraform",
    "github-mcp-server": "github",
    "supabase-mcp": "supabase",
    "context7": "context7",
    "claude-delegate": "claude code",
    "codex-delegate": "codex",
}
ENGLISH = {
    "experience": "Would you like plain language or technical detail?",
    "conversation_language": "Which language should we use for the interview?",
    "mode": "New project, adoption, feature, repair, migration or review?",
    "name": "What is the project called?",
    "goal": "What outcome do you want?",
    "users": "Who will use it and what can each person do?",
    "platforms": "Where will people use it (web, mobile, desktop or elsewhere)?",
    "stack": "Which programming languages or frameworks are required?",
    "autonomy": "Should we help choose the technology or do you have a preference?",
    "budget": "Prioritize low initial cost or allow a standard budget for maintenance?",
    "languages": "Which interface languages and reading directions do you need?",
    "constraints": "What time, cost and access limits apply?",
    "acceptance": "What must work for you to accept the product?",
    "conflict": "If two people request the same slot at once, whose booking wins?",
    "exam_timeout": "What happens to answers if the connection drops before the exam ends?",
    "stock": "What if two customers order the last item?",
    "offline": "What should work without internet access?",
    "data": "What information must be stored?",
    "privacy": "Who may view or change sensitive information?",
    "failure": "What should happen if a request fails or repeats?",
    "hardware": "Which board and devices are needed for testing?",
    "controls": "How does the player control the game and how do we measure performance?",
    "evaluation": "What makes an answer useful and when should the system abstain?",
    "preserve": "What behavior must stay unchanged?",
}
FOLLOW = {
    "booking": ("conflict", "لو شخصين طلبوا نفس الموعد بنفس اللحظة، مين بيتأكد حجزه؟"),
    "education": (
        "exam_timeout",
        "شو بصير بالإجابات إذا انقطع الاتصال قبل نهاية الامتحان؟",
    ),
    "shop": ("stock", "كيف بنعالج طلبين لآخر قطعة؟"),
    "mobile": ("offline", "شو لازم يشتغل بدون إنترنت؟"),
    "database": ("data", "شو البيانات اللي لازم نحفظها؟"),
    "sensitive": ("privacy", "مين مسموح له يشوف أو يعدّل البيانات الحساسة؟"),
    "api": ("failure", "كيف نتصرف إذا فشل الطلب أو تكرر؟"),
    "embedded": ("hardware", "شو اللوحة والأجهزة المطلوبة للاختبار؟"),
    "gaming": ("controls", "كيف اللاعب بتحكم باللعبة وكيف بنقيس الأداء؟"),
    "ai-ml": ("evaluation", "كيف بتقيس جودة الإجابة ومتى لازم يمتنع النظام؟"),
}


PLAIN_LANGUAGE = {
    "platforms": ("وين بدك الناس تستخدم المنتج؟", "Where will people use the product?"),
    "privacy": ("مين يشوف كل معلومة ومين يقدر يغيّرها؟", "Who can see each detail and who can change it?"),
    "failure": ("إذا ما وصل تأكيد الطلب، شو لازم يظهر للمستخدم؟",
                "If someone gets no confirmation, what should they see?"),
}
TECHNICAL = {
    "platforms": ("ما أنظمة التشغيل وإصداراتها والمتصفحات المطلوبة؟",
                  "Which operating systems, versions and browsers must be supported?"),
    "privacy": ("ما قواعد الوصول والاحتفاظ بالبيانات حسب الدور؟",
                "Which access controls and retention rules apply per role?"),
    "failure": ("ما سياسة المهلة وإعادة المحاولة ومنع تكرار الأثر؟",
                "Which timeouts, retries and idempotency rules apply?"),
}

FAILURE_TESTS = {
    "conflict": (
        "أرسل طلبين متزامنين لنفس الموعد وتحقق من تأكيد حجز واحد فقط وفق الأولوية المتفق عليها.",
        "Submit two concurrent requests for the same slot. Confirm exactly one booking using the agreed priority.",
    ),
    "exam_timeout": (
        "احفظ إجابتين وافصل الشبكة قبل الثالثة. بعد إعادة الاتصال تحقق من بقاء الإجابتين وتطبيق القرار على الثالثة مرة واحدة.",
        "Save two answers, disconnect during the third and reconnect. Verify both saved answers remain and apply the agreed rule to the third exactly once.",
    ),
}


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
    return dict(query=comparison["research_query"], stacks=sorted(c["stack"] for c in choices))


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


def analyze(a, entries):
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
    flags = {name for name, pattern in RULES.items() if match(pattern, text)}
    questions = {}
    stack = a.get("stack")
    autonomy = a.get("autonomy")
    if unresolved(stack) and not autonomy:
        questions["conversation_language"] = "لغة الحوار؟ Interview language?"
    questions.update(BASE)
    delegated = unresolved(stack) and (
        autonomy == "delegate"
        or (not autonomy and stack in ("undecided", "لم أحدد بعد"))
    )
    if delegated:
        del questions["stack"]
        questions["budget"] = (
            "نخفّض التكلفة الأولية أو نخصص ميزانية عادية لتسهيل الصيانة؟"
        )
    elif unresolved(stack) and not autonomy and a.get("experience") != "technical":
        del questions["stack"]
        if a.get("experience"):
            questions["autonomy"] = "بدك نساعدك تختار التقنية أو عندك تفضيل؟"
        else:
            questions["experience"] = "تفضّل شرح مبسّط أو تفاصيل تقنية؟"
    for tag, (key, q) in FOLLOW.items():
        if tag in flags:
            questions[key] = q
    if a.get("mode") in ("existing", "feature", "repair", "migrate", "review"):
        questions["preserve"] = "شو السلوك اللي لازم يظل شغال بدون تغيير؟"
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
