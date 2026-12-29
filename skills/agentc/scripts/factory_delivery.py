"""Evidence checks and Arabic handoff documents for the bundled, offline app."""

import hashlib
import json
import re

from customize import check

STAGES = {
    "spec": ("Planner", {"installed"}),
    "build": ("Developer", {"built", "resumed", "repaired"}),
    "review": ("Reviewer", {"passed"}),
}
ACTIONS = {
    "cart": "اختر «أضف للسلة» بجانب منتج ثم راجع المجموع. لحذف قطعة اضغط «حذف» في السلة.",
    "checkout": "أضف منتجاً للسلة واضغط «تأكيد تجريبي بدون دفع». يُحفظ المجموع وتُفرغ السلة دون تحصيل أموال.",
    "summary": "قارن أعداد السجلات قبل إضافة سجل وبعد حذفه. تتغير الأعداد مع كل تعديل.",
}


def manifest(files):
    """Generate GNU sha256sum lines for the flat UTF-8 payload, excluding this index."""
    check(bool(files), "Empty delivery")
    lines = []
    for name, text in sorted(files.items()):
        check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name)
              and name != "SHA256SUMS" and isinstance(text, str), "Invalid delivery entry")
        lines.append(hashlib.sha256(text.encode("utf-8")).hexdigest() + "  " + name + "\n")
    return "".join(lines)


def _verify(plan, models, events, pins):
    features = plan["board"]["features"]
    ids = {feature["id"] for feature in features}
    check(ids and len(ids) == len(features) and set(models) == ids, "Missing or duplicate feature")
    check(set(pins) == {*plan["mcp"], *("local-" + key for key in ids)}
          and all(isinstance(pin, str) and re.fullmatch("[0-9a-f]{64}", pin)
                  for pin in pins.values()), "Missing or invalid tool pin")
    tasks = plan["board"]["tasks"]
    index = {task["id"]: task for task in tasks}
    check(len(tasks) == len(index) == len(ids) * len(STAGES), "Incomplete task plan")
    for feature in features:
        key = feature["id"]
        model = models[key]
        check(model["id"] == key and model["title"] == feature["title"]
              and model["acceptance"] == feature["acceptance"], "Model differs from feature")
        depends = {dep + "-review" for dep in feature["depends"]}
        for stage, (role, _) in STAGES.items():
            task_id = key + "-" + stage
            task = index.get(task_id)
            check(task and task["role"] == role and task["feature"] == key
                  and set(task["depends"]) == depends, "Task scope mismatch")
            depends = {task_id}
    done = {}
    retries = set()
    for event in events:
        task, status = event["task"], event["status"]
        check(task in index and task not in done and set(index[task]["depends"]) <= done.keys(),
              "Unexpected or out-of-order evidence")
        stage = task.rsplit("-", 1)[1]
        if (stage, status) in (("build", "retry"), ("review", "rebuild")):
            check(task not in retries, "Retry limit exceeded")
            retries.add(task)
            continue
        check(status in STAGES[stage][1], "Unsuccessful task evidence")
        done[task] = status
    check(done.keys() == index.keys(), "Incomplete task evidence")
    return done, len(retries)


def _usage(model):
    if model.get("operation"):
        return ACTIONS[model["operation"]]
    fields = "، ".join(field["label"] for field in model["fields"])
    steps = [f"أدخل {fields} ثم اضغط «إضافة»."]
    if model.get("unique"):
        unique = "، ".join(model["fields"][i]["label"] for i in model["unique"])
        steps.append(f"تجنّب تكرار القيم نفسها في {unique}.")
    if model.get("toggle"):
        steps.append("اضغط «إنجاز» لإكمال المهمة أو «تراجع» لإعادة فتحها.")
    if "sum" in model:
        steps.append("راجع المجموع تحت السجلات.")
    steps.append("لإزالة السجل اضغط «" + model.get("action", "حذف") + "».")
    return " ".join(steps)


def extra_files(plan, models, events, pins):
    """Generate only after the caller has checked syntax and rerun the combined test script."""
    done, retries = _verify(plan, models, events, pins)
    features = plan["board"]["features"]
    ordered = [models[f["id"]] for f in features]
    names = "، ".join(model["title"] for model in ordered)
    storage = "agentc-" + plan["id"]
    readme = f"""# تجربة التطبيق محلياً

تتضمن هذه الحزمة {names}.

فك ضغط الحزمة في مجلد مستقل وافتح `index.html` بمتصفح حديث. التطبيق يعمل دون خادم.
استعمل بيانات تجريبية فقط. لا توجد حسابات أو مزامنة أو مدفوعات حقيقية.

راجع [دليل الاستخدام](USER_GUIDE.md) ثم [تقرير الاختبار](QA_REPORT.md).
يوضح [التصميم](ARCHITECTURE.md) طريقة حفظ البيانات، ويشرح [دليل التسليم](DEPLOYMENT.md) التحقق من الملفات والتراجع.

قبل مشاركة الحزمة راجع وصف المشروع في `plan.json` وعنوان الصفحة، فقد يحتويان على نص طلبك.
"""
    usage = ["# دليل الاستخدام", ""]
    architecture = [
        "# بنية التطبيق", "",
        "تجمع الصفحة الواجهة والمنطق في ملف HTML واحد. تدير JavaScript السجلات في الذاكرة وتحاول حفظها في تخزين المتصفح.",
        f"مفتاح التخزين هو `{storage}`. يتضمن [نموذج البيانات](DATA_MODEL.json) تعريف الحقول والعمليات.",
        "يتضمن كل سجل مصفوفة نصية `data` مرتبة حسب الحقول. تتضمن سجلات النماذج أيضاً حالة `done`.",
        "شغّل المصنع الأدوات في مرحلة البناء. لا يحتاج المستخدم إلى MCP لتشغيل الصفحة.", "",
        "## اعتماديات الميزات عند البناء", "",
    ]
    qa = ["# تقرير التحقق المحلي", "",
          f"اكتملت {len(done)} مهمة تخص {len(features)} ميزة. عدد أحداث إعادة المحاولة أو إعادة البناء {retries}.",
          "تتضمن المهام إعداد المهارات وبناء النماذج ومراجعتها. لا يمثّل عدد المهام عدد حالات الاختبار.", "",
          "## نتائج فحوص المنطق", ""]
    labels = {"built": "بناء جديد", "resumed": "إعادة استخدام نموذج مطابق", "repaired": "إصلاح نموذج"}
    for feature, model in zip(features, ordered):
        title = model["title"]
        usage.extend(["## " + title, "", _usage(model), ""])
        dependencies = "، ".join(models[dep]["title"] for dep in feature["depends"])
        architecture.append(f"- {title} · " + (f"يعتمد على {dependencies}" if dependencies else "مستقل"))
        key = feature["id"]
        qa.append(f"- {title} · {labels[done[key + '-build']]} · اجتاز `{key}-review`")
    usage.append("إذا تعذر حفظ البيانات فقد تضيع عند إعادة التحميل. لا تُدخل أي بيانات حساسة.")
    qa.extend(["", "يتحقق البناء من صياغة JavaScript ويشغّل فحوص المنطق لكل ميزة ثم يعيد تشغيلها معاً.",
               "أعد تشغيل الفحوص باستخدام Node.js من داخل مجلد الحزمة.", "",
               "```sh", "node test.cjs", "```", "",
               "راجع سجل الخطوات في `checks.json` وبصمات الأدوات في `tools.lock`.",
               "لا تغطي هذه الفحوص تفاعل المتصفح أو أمن النشر أو أي خدمة حية.", "",
               "## سيناريوهات للمراجعة اليدوية", ""])
    qa.extend("- " + f["title"] + " · " + f["acceptance"] for f in features)
    return {
        "README.md": readme,
        "USER_GUIDE.md": "\n".join(usage) + "\n",
        "ARCHITECTURE.md": "\n".join(architecture) + "\n",
        "DATA_MODEL.json": json.dumps({"storageKey": storage, "models": ordered},
                                      ensure_ascii=False, indent=2) + "\n",
        "QA_REPORT.md": "\n".join(qa) + "\n",
        "DEPLOYMENT.md": """# التحقق والتراجع محلياً

1. احتفظ بالنسخة السابقة في مجلد منفصل. قارن بصمة ZIP بسجل موثوق من المصنع إن توفر.
2. فك الضغط في مجلد جديد وشغّل `sha256sum -c SHA256SUMS` على Linux من داخل المجلد.
3. عند فشل التحقق توقف واطلب الحزمة الأصلية. تكشف القائمة تغيّر المحتوى ولا تثبت هوية ناشر الحزمة بمفردها.
4. افتح `index.html` وجرّب سيناريوهات المراجعة اليدوية ببيانات مؤقتة.
5. للتراجع أغلق الصفحة وافتح النسخة السابقة. استعادة الملفات لا تستعيد بيانات المتصفح. قد يختلف التخزين باختلاف المسار أو النسخة.

لم يُنشر التطبيق على أي خدمة. يتطلب النشر العام مراجعة منفصلة للخصوصية والتحكم بالوصول والتخزين.
""",
    }
