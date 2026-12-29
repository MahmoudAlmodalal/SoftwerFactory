"""Turn a brief or an untrusted model response into a reviewable Studio backlog.

No model invocation, tool selection or execution privileges are accepted here.
"""
import hashlib
import json
import re
from pathlib import Path

import planning
from customize import ID, check
from studio_guided import _allowed


# Dependencies here are conditional on the corresponding feature being requested.
# The order is for presentation only. The scheduler orders execution.
RULES = {
    "storage": (r"مزامن|قاعدة بيانات|قواعد بيانات|\b(?:database|sync|storage)\b",
                "مزامنة البيانات", (), "احفظ سجلاً وأعد قراءته بعد إعادة التشغيل واختبر تعارض تعديلين"),
    "identity": (r"دخول|حسابات|صلاحيات|\b(?:login|auth|permissions|sign in|accounts)\b",
                 "الحسابات والصلاحيات", ("storage",), "اختبر دخول المستخدم ورفض الوصول إلى بيانات حساب آخر"),
    "students": (r"طلاب|طلبة|تلاميذ|\bstudents?\b", "ملفات الطلاب", ("identity",),
                 "أضف طالباً وتحقق من عدم تكرار رقم التسجيل"),
    "teachers": (r"مدرسين|معلمين|أساتذة|\b(?:teachers?|instructors?)\b", "ملفات المدرسين",
                 ("identity",), "اربط المدرس بمادته وتحقق من منع تعديل مواد غيره"),
    "courses": (r"مواد دراسية|دروس|دورات|مساقات|\b(?:lessons?|courses?)\b", "المحتوى الدراسي",
                ("teachers",), "أنشئ درساً وتحقق أن المسودة لا تظهر في قائمة المنشور"),
    "exams": (r"امتحان|اختبار(?:ات)? دراس|\b(?:exams?|quizzes|quiz)\b", "الامتحانات",
              ("students", "teachers", "courses"), "تحقق من حفظ الإجابات ورفض تسليم المحاولة نفسها مرتين"),
    "invoices": (r"فواتير|فاتورة|\binvoices?\b", "الفواتير", ("contacts", "catalog"),
                 "طابق المجموع مع بنود الفاتورة وتحقق من عدم تكرار رقمها"),
    "payments": (r"دفع|\b(?:payments?|stripe)\b", "الدفع الحقيقي", ("checkout", "invoices", "students"),
                 "اختبر النجاح والرفض ومنع تكرار الخصم بحساب اختبار فقط"),
    "messages": (r"إشعار|اشعار|تذكير|رسائل|واتس|\b(?:sms|email|notifications?|reminders?)\b",
                 "الإشعارات", ("booking", "identity", "payments", "exams"),
                 "تحقق بمحاكاة من تسليم الإشعار مرة واحدة ووقف الإرسال عند الإلغاء"),
    "api": (r"واجهة برمج|\b(?:api|graphql|rest)\b", "واجهة البرمجة", ("storage", "identity"),
            "اختبر استجابة ناجحة ورفض المدخلات المخالفة للعقد برسالة مفيدة"),
    "reports": (r"تقارير|تقرير|\breports?\b", "التقارير", ("expenses", "invoices", "exams", "api"),
                "قارن التقرير بسجلات اختبار معروفة وجرّب فترة بلا بيانات"),
    "export": (r"تصدير|\bexport\b", "تصدير البيانات", ("reports", "invoices"),
               "تحقق من إمكانية فتح الملف ومطابقة المحتوى للمصدر والتعامل مع البيانات الفارغة"),
    "deployment": (r"نشر|استضاف|\b(?:deployment|deploy|hosting)\b", "النشر", (),
                   "اختبر التشغيل والتراجع في بيئة تجريبية محلية دون نشر خارجي"),
}
TERMS = re.compile(r"[,،;؛\n]+|\s+(?:and|then|with|ثم|مع|و)\s+", re.I)
MAX_FEATURES = 48
INTEGRATION = {
    "id": "integration", "title": "ربط الميزات واختبار رحلة المستخدم",
    "acceptance": "ينجح اختبار الرحلة الكاملة مع التحقق من النتائج ومعالجة الأخطاء",
    "allowed_paths": ["index.html", "app.js", "style.css", "tests/app.test.js"],
}


def _text(value, limit):
    check(isinstance(value, str) and 0 < len(value.strip()) <= limit and "\0" not in value,
          "Expected a nonempty bounded string")
    return value.strip()


def _keys(pairs):
    out = {}
    for key, value in pairs:
        check(key not in out, "Duplicate JSON field")
        out[key] = value
    return out


def validate_plan(payload):
    """Validate a JSON string, feature list or {'features': [...]} from a model.

    Optional file scopes default to new web modules. The final integration task
    always waits for the rest of the plan. Reject overlapping parallel writes.
    """
    if isinstance(payload, str):
        check(len(payload.encode()) <= 256 * 1024, "Plan too large")
        try:
            payload = json.loads(payload, object_pairs_hook=_keys)
        except RecursionError as exc:
            raise ValueError("Plan is too deeply nested") from exc
    if isinstance(payload, dict):
        check(set(payload) == {"features"}, "Expected only features")
        payload = payload["features"]
    check(isinstance(payload, list) and 1 <= len(payload) <= MAX_FEATURES + 1,
          "Expected a bounded feature list")
    items = {}
    names = set()
    for feature in payload:
        check(isinstance(feature, dict) and set(feature) <= {
            "id", "title", "depends", "acceptance", "allowed_paths"
        }, "Unknown feature fields")
        key = feature.get("id")
        check(isinstance(key, str) and ID.fullmatch(key) and key.casefold() not in names,
              "Invalid or duplicate feature ID")
        names.add(key.casefold())
        deps = feature.get("depends", [])
        check(isinstance(deps, list) and len(deps) <= MAX_FEATURES
              and all(isinstance(d, str) and ID.fullmatch(d) for d in deps)
              and len(deps) == len(set(deps)), "Expected distinct dependency IDs")
        paths = feature.get("allowed_paths", INTEGRATION["allowed_paths"] if key == "integration"
                            else [f"src/{key}.js", f"tests/{key}.test.js"])
        check(isinstance(paths, list) and 1 <= len(paths) <= 20
              and all(isinstance(p, str) and len(p.encode()) <= 255 and _allowed(p)
                      and Path(p).suffix for p in paths)
              and len({p.casefold() for p in paths}) == len(paths),
              "Expected distinct non-private project filenames")
        items[key] = dict(id=key, title=_text(feature.get("title"), 4000),
                          acceptance=_text(feature.get("acceptance"), 5000),
                          depends=list(deps), allowed_paths=list(paths))
    final = items.pop("integration", None)
    check(1 <= len(items) <= MAX_FEATURES, "Include at least one implementation feature")
    check(final or "integration" not in names, "Reserve integration for the final step")
    if final:
        check(set(final["depends"]) <= items.keys(), "Unknown integration dependency")
    else:
        final = dict(INTEGRATION, allowed_paths=list(INTEGRATION["allowed_paths"]))
    final["depends"] = list(items)
    items["integration"] = final
    ordered = planning.schedule({"features": list(items.values())})["features"]
    ancestors = {}
    owners = {}
    result = []
    for row in ordered:
        key = row["id"]
        parents = set(row["depends"])
        ancestors[key] = parents.union(*(ancestors[parent] for parent in parents))
        for path in row["allowed_paths"]:
            previous = owners.get(path.casefold())
            check(not previous or previous in ancestors[key], "Parallel tasks overlap on " + path)
            owners[path.casefold()] = key
        result.append(items[key])
    final["depends"] = [item["id"] for item in result[:-1]]
    return result


def positive_intent(goal):
    """Remove explicit payment exclusions before matching features in either flow."""
    return re.sub(
        r"(?:بدون|دون|بلا|من غير|لا أريد|ما بدي)\s+(?:خاصية\s+)?(?:ال)?دفع(?:\s+(?:ال)?إلكتروني)?"
        r"|\b(?:no|without)\s+(?:online\s+)?(?:payments?|checkout)\b", " ", goal, flags=re.I
    ).strip()


def draft(goal, local_features, pending):
    """Preserve local dependencies and expand new capabilities and free-text tasks."""
    original = _text(goal, 4000)
    goal = positive_intent(original)
    check(goal, "اكتب ميزة مطلوبة للمشروع")
    features = {f["id"]: {field: f[field] for field in ("id", "title", "acceptance", "depends")}
                for f in local_features}
    local = json.loads(Path(__file__).with_name("factory_skills.json").read_text())
    # A payment request alone also enables the *demo* cart. Keep those local
    # dependencies out of real systems such as tuition collection.
    if ("checkout" in features and not any(re.search(local[k]["match"], goal, re.I)
            for k in ("catalog", "cart"))):
        for key in ("checkout", "catalog", "cart"):
            features.pop(key, None)
        for item in features.values():
            item["depends"] = [d for d in item["depends"] if d in features]
    patterns = [local[k]["match"] for k in features if k in local]
    clauses = [p.strip() for p in TERMS.split(goal) if p.strip()]
    # The factory reports the entire goal as pending when no local app matches.
    extras = [item for item in pending if item.strip() not in (goal, original)]
    for key, (pattern, title, _, acceptance) in RULES.items():
        if re.search(pattern, goal, re.I) or title in extras:
            features.setdefault(key, dict(id=key, title=title, acceptance=acceptance, depends=[]))
            patterns.append(pattern)
    for part in [*clauses, *extras]:
        if (any(part == f["title"] for f in features.values())
                or any(re.search(p, part, re.I) for p in patterns)):
            continue
        key = "feature-" + hashlib.sha256(part.casefold().encode()).hexdigest()[:12]
        features.setdefault(key, dict(id=key, title=part, depends=[],
                                     acceptance=f"اختبر {part} بحالتي نجاح وفشل وسجّل النتيجة"))
    for key, feature in features.items():
        if key in RULES:
            feature["depends"] = [parent for parent in RULES[key][2] if parent in features]
        if key == "reports" and not feature["depends"]:
            feature["depends"] = [k for k in features if k in local and k != "dashboard"]
        if key == "export":
            feature["title"] = next((p for p in clauses if re.search(RULES[key][0], p, re.I)),
                                    feature["title"])
            if not feature["depends"]:
                feature["depends"] = [k for k in features if k not in ("export", "deployment")]
        if key == "deployment":
            feature["depends"] = [k for k in features if k != key]
    return validate_plan(list(features.values()))


def brief(goal, features):
    """Produce a traceable requirements and architecture summary for review."""
    ordered = validate_plan(features)
    waves = planning.schedule({"features": ordered})["features"]
    return {
        "prd": {
            "goal": _text(goal, 4000),
            "requirements": [{k: f[k] for k in ("id", "title", "acceptance")} for f in ordered],
        },
        "architecture": {
            "components": [{k: f[k] for k in ("id", "depends", "allowed_paths", "wave")}
                           for f in waves],
            "decisions": [
                "كل ميزة تملك ملفات محددة وتنتظر مراجعة اعتمادياتها قبل بدء التنفيذ.",
                "تُختبر التكاملات الخارجية بالمحاكاة حتى اعتماد بيئة الاختبار وصلاحياتها.",
                "يختبر المسار الأخير رحلة المستخدم عبر مكوّنات المشروع مجتمعة.",
            ],
        },
    }
