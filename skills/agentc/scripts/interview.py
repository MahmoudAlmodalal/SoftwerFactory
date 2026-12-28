"""Suggest questions and catalog entries without activating external code."""

import re

BASE = {
    "mode": "مشروع جديد، قائم، إضافة، إصلاح أو مراجعة؟",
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
    questions = dict(BASE)
    for tag, (key, q) in FOLLOW.items():
        if tag in flags:
            questions[key] = q
    if a.get("mode") in ("existing", "feature", "repair", "review"):
        questions["preserve"] = "شو السلوك اللي لازم يظل شغال بدون تغيير؟"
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
    return {
        "questions": {k: q for k, q in questions.items() if not a.get(k)},
        "signals": sorted(flags),
        "proposals": list(candidates.values()),
        "alternatives": alternatives,
        "gaps": sorted(categories - covered),
        "activated": [],
    }
