"""Interactive fallback for users outside a coding agent."""

import json

from diagrams import TRIPLES, VIEWS
from interview import words

CHOICES = {
    "mode": ["new", "existing", "feature", "repair", "review"],
    "platforms": ["ويب", "جوال", "سطح المكتب", "API", "CLI"],
    "languages": ["العربية", "English", "العربية والإنجليزية"],
    "stack": [
        "لم أحدد بعد",
        "Django + React + PostgreSQL",
        "Flutter",
        "Next.js",
        "Laravel",
    ],
}
FORMATS = {
    "journey": "خطوات الرحلة بالترتيب، افصل بينها بفاصلة",
    "components": "مكونات مسار الطلب بالترتيب، افصل بينها بفاصلة",
    "states": "الحالات بالترتيب، افصل بينها بفاصلة",
    "pipeline": "مراحل التسليم بالترتيب، افصل بينها بفاصلة",
    "services": "أسماء الخدمات الخارجية مفصولة بفاصلة",
    "relations": 'علاقات البيانات، مثال [["Student","||--o{","Exam","takes"]]',
}


def run(a, preview, save):
    print("AgentC · المقابلة المحلية\nEnter لتأجيل السؤال. اكتب :q للحفظ والخروج.")

    def ask(key, question):
        print("\n" + question)
        options = CHOICES.get(key, [])
        if options:
            print("  ".join(f"{i}. {x}" for i, x in enumerate(options, 1)))
        value = input(f"{key} > ").strip()
        if value == ":q":
            save()
            raise SystemExit
        if value.isdigit() and 1 <= int(value) <= len(options):
            return options[int(value) - 1]
        return value

    seen = set()
    while True:
        q = preview(a)["questions"]
        key = next((k for k in q if k not in seen), None)
        if not key:
            break
        seen.add(key)
        reply = ask(key, q[key])
        if reply:
            a[key] = reply
            save()
    result = preview(a)
    print("\nترشيحات فقط، بدون تفعيل")
    for item in result["proposals"]:
        print("•", item["id"], "—", item["responsibility"], "·", item["reason"])
    print("تخصصات تحتاج تغطية:", ", ".join(result["gaps"]) or "—")
    ids = list(VIEWS)
    for i, (key, v) in enumerate(VIEWS.items(), 1):
        print(
            i, key, "·", v[0], "★" if key in result["diagrams"]["recommended"] else ""
        )
    while True:
        choice = ask(
            "diagrams",
            "اختر أرقاماً بفواصل أو recommended للمقترح ★ أو all للكل أو none للتأجيل",
        )
        if not choice:
            return False
        selected = [
            ids[int(k) - 1] if k.isdigit() and 1 <= int(k) <= len(ids) else k
            for k in words(choice)
        ]
        if choice in ("all", "none", "recommended") or (
            selected and set(selected) <= set(ids)
        ):
            a["diagrams"] = ",".join(selected)
            save()
            break
        print("نوع غير معروف، راجع القائمة.")
    for key in preview(a)["diagrams"]["missing"]:
        _, _, question, field, *_ = VIEWS[key]
        while True:
            reply = ask(
                field, question + " " + FORMATS.get(field, 'مثال [["A","action","B"]]')
            )
            if not reply:
                break
            try:
                a[field] = (
                    json.loads(reply)
                    if field in TRIPLES or field == "relations"
                    else reply
                )
            except json.JSONDecodeError:
                print("اكتب مصفوفة JSON صالحة.")
                continue
            if key not in preview(a)["diagrams"]["missing"]:
                save()
                break
            print(preview(a)["diagrams"]["missing"][key])
    plan = preview(a)
    if plan["diagrams"]["missing"] or not a.get("name"):
        print("تم حفظ المقابلة. أكمل المعلومات الناقصة قبل التوليد.")
        return False
    print("المختار:", ", ".join(plan["diagrams"]["selected"]) or "—")
    return ask("generate", "اكتب 1 لتوليد نسخة مراجعة أو Enter للحفظ فقط") == "1"
