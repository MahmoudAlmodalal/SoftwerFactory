"""Interactive fallback for users outside a coding agent."""

import json

from diagrams import TRIPLES, VIEWS
from interview import words

CHOICES = {
    "mode": ["new", "existing", "feature", "repair", "review", "migrate"],
    "conversation_language": ["ar", "en"],
    "experience": ["nontechnical", "technical"],
    "autonomy": ["delegate", "manual"],
    "budget": ["low", "standard"],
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
ENGLISH_CHOICES = {
    **CHOICES,
    "platforms": ["web", "mobile", "desktop", "API", "CLI"],
    "languages": ["Arabic RTL", "English LTR", "Arabic RTL and English LTR"],
    "stack": ["undecided", *CHOICES["stack"][1:]],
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
    english = a.get("conversation_language") == "en"
    choices = ENGLISH_CHOICES if english else CHOICES
    print(
        "AgentC · Press Enter to defer a question or :q to save and quit."
        if english
        else "AgentC · المقابلة المحلية\nEnter لتأجيل السؤال. اكتب :q للحفظ والخروج."
    )

    def ask(key, question):
        import customize
        print("\n" + question)
        options = ["preserve", "migrate"] if key.startswith("conflict-") else choices.get(key, [])
        row = customize.settings(a.get("studio", {}))["questions"].get(key, {})
        if row.get("type") == "choice":
            options = row["options"]
        if options:
            print("  ".join(f"{i}. {x}" for i, x in enumerate(options, 1)))
        value = input(f"{key} > ").strip()
        if value == ":q":
            save()
            raise SystemExit
        if value.isdigit() and 1 <= int(value) <= len(options):
            return options[int(value) - 1]
        if value and key.startswith("x_"):
            customize.validate_reply(row, value, key)
        return value

    seen = set()
    while True:
        q = preview(a)["questions"]
        key = next((k for k in q if k not in seen), None)
        if not key:
            break
        seen.add(key)
        reply = ask(key, q[key])
        if reply and key.startswith("conflict-"):
            while reply and reply not in ("preserve", "migrate"):
                reply = ask(key, q[key])
            if reply:
                a.setdefault("decisions", {})[key] = reply
        elif reply:
            a[key] = reply
            if key == "conversation_language":
                english = reply == "en"
                choices = ENGLISH_CHOICES if english else CHOICES
        else:
            a.setdefault("deferred", []).append(key)
        save()
    result = preview(a)
    comparison = result["technology"]
    if comparison:
        if comparison["unsupported"]:
            print(
                "Unsupported platforms" if english else "منصات خارج المقارنة",
                ", ".join(comparison["unsupported"]),
            )
        if comparison["recommendation"]:
            for index, item in enumerate(
                [comparison["recommendation"], *comparison["alternatives"]]
            ):
                print(
                    "★" if not index else "•",
                    item["stack"],
                    "·",
                    item["cost"],
                    "·",
                    item["maintenance"],
                )
    if result.get("domain_pack"):
        pack = result["domain_pack"]
        for scenario in pack["acceptance"]:
            print("Proposed test" if english else "اختبار مقترح", scenario)
        if pack["expert_review"]:
            print("Expert review required" if english else "تتطلب مراجعة مختص")
    for key, check in result["failure_checks"].items():
        print(key, "·", check["decision"] or ("Open" if english else "غير محسوم"))
        print("Proposed test" if english else "اختبار مقترح", check["proposed_test"])
    print(
        "\nSuggestions only. Nothing activated."
        if english
        else "\nترشيحات فقط، بدون تفعيل"
    )
    for item in result["proposals"]:
        print("•", item["id"], "—", item["responsibility"], "·", item["reason"])
    print(
        "Coverage gaps" if english else "تخصصات تحتاج تغطية:",
        ", ".join(result["gaps"]) or "—",
    )
    ids = list(VIEWS)
    for i, (key, v) in enumerate(VIEWS.items(), 1):
        print(
            i,
            key,
            "·",
            v[1 if english else 0],
            "★" if key in result["diagrams"]["recommended"] else "",
        )
    while True:
        choice = ask(
            "diagrams",
            "Choose comma-separated numbers, recommended ★, all or none"
            if english
            else "اختر أرقاماً بفواصل أو recommended للمقترح ★ أو all للكل أو none للتأجيل",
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
        print(
            "Unknown diagram. Check the list."
            if english
            else "نوع غير معروف، راجع القائمة."
        )
    for key in preview(a)["diagrams"]["missing"]:
        _, _, question, field, *_ = VIEWS[key]
        prompt = question + " " + FORMATS.get(field, 'مثال [["A","action","B"]]')
        if english:
            format_hint = "comma-separated names"
            if field in TRIPLES:
                format_hint = '[["A","action","B"]]'
            elif field == "relations":
                format_hint = '[["Student","||--o{","Exam","takes"]]'
            prompt = f"Provide {field} for {key} ({format_hint})"
        while True:
            reply = ask(field, prompt)
            if not reply:
                break
            try:
                a[field] = (
                    json.loads(reply)
                    if field in TRIPLES or field == "relations"
                    else reply
                )
            except json.JSONDecodeError:
                print(
                    "Enter a valid JSON array."
                    if english
                    else "اكتب مصفوفة JSON صالحة."
                )
                continue
            if key not in preview(a)["diagrams"]["missing"]:
                save()
                break
            print(preview(a)["diagrams"]["missing"][key])
    plan = preview(a)
    if plan["diagrams"]["missing"] or not a.get("name"):
        print(
            "Saved. Complete the missing fields before generating."
            if english
            else "تم حفظ المقابلة. أكمل المعلومات الناقصة قبل التوليد."
        )
        return False
    print(
        "Selected" if english else "المختار:",
        ", ".join(plan["diagrams"]["selected"]) or "—",
    )
    return (
        ask(
            "generate",
            "Enter 1 to generate a review or press Enter to save"
            if english
            else "اكتب 1 لتوليد نسخة مراجعة أو Enter للحفظ فقط",
        )
        == "1"
    )
