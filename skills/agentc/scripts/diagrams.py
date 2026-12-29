"""Generate only requested views from structured interview facts."""

import hashlib
import json
import re
from difflib import unified_diff
from itertools import pairwise

from interview import words

VIEWS = {
    "context": (
        "سياق النظام",
        "C4 · Context",
        "مين بيتعامل مع النظام؟",
        "users",
        "هل تظهر الجهات الخارجية؟",
        "راجع حدود النظام مع صاحب المشروع.",
    ),
    "journey": (
        "رحلة المستخدم",
        "User flow",
        "شو خطوات المستخدم؟",
        "journey",
        "هل تظهر حالات الفشل؟",
        "اختبر رحلة غير ناجحة أيضاً.",
    ),
    "components": (
        "المكونات",
        "Components",
        "كيف تتواصل المكونات؟",
        "components",
        "هل في اعتماد متبادل؟",
        "راجع مسؤولية كل مكون.",
    ),
    "sequence": (
        "تسلسل الطلبات",
        "UML · Sequence",
        "مين يرسل الطلب ولمن؟",
        "messages",
        "ماذا لو تكرر الطلب؟",
        "جرّب إعادة الإرسال.",
    ),
    "state": (
        "الحالات",
        "UML · State",
        "ما الانتقالات المسموحة؟",
        "states",
        "هل توجد حالة عالقة؟",
        "اختبر الانتقالات غير الصالحة.",
    ),
    "data": (
        "علاقات البيانات",
        "ERD",
        "كيف ترتبط الكيانات؟",
        "relations",
        "هل التعددية صحيحة؟",
        "طابق القيود مع شروط القبول.",
    ),
    "trust": (
        "تدفق البيانات",
        "DFD",
        "وين تنتقل البيانات؟",
        "flows",
        "هل تعبر بيانات حساسة حدود الثقة؟",
        "تحقق من الحد الأدنى للبيانات المتبادلة.",
    ),
    "deployment": (
        "النشر",
        "Deployment",
        "وين تشتغل الخدمات؟",
        "hosts",
        "ماذا لو فشلت الترقية؟",
        "راجع مسار الاستعادة.",
    ),
    "integrations": (
        "التكاملات",
        "Integration",
        "ما الخدمات المتصلة؟",
        "services",
        "ماذا لو تعطلت خدمة؟",
        "حدد السلوك عند انتهاء المهلة.",
    ),
    "usecase": (
        "حالات الاستخدام",
        "Use cases",
        "مين يقدر يعمل شو؟",
        "actions",
        "هل تظهر صلاحيات كل دور؟",
        "راجع الأفعال مع كل دور.",
    ),
    "network": (
        "الشبكة",
        "Network",
        "كيف تتصل نقاط الشبكة؟",
        "links",
        "هل هناك اتصال غير مطلوب؟",
        "طابق الروابط مع القيود المعتمدة.",
    ),
    "pipeline": (
        "مسار التسليم",
        "CI/CD",
        "ما مراحل التحقق والنشر؟",
        "pipeline",
        "هل يمكن تخطي التحقق؟",
        "راجع الموافقات ونقاط الفشل.",
    ),
}
ALIASES = {"components": "edges", "journey": "steps", "state": "transitions"}
TRIPLES = {"messages", "flows", "hosts", "actions", "links", *ALIASES.values()}


def label(s):
    if not isinstance(s, str):
        raise TypeError("Expected a text label")
    result = re.sub(r"[^\w .+/@،؟-]", " ", s, flags=re.UNICODE).strip()
    if not result or len(result) > 150:
        raise ValueError("Labels must contain 1–150 readable characters")
    return result


def draw(k, a):
    field = VIEWS[k][3]
    alt = ALIASES.get(k)
    if alt and a.get(alt):
        field = alt
    value = a.get(field)
    if not value:
        raise ValueError("Missing " + field)
    if k == "data":
        lines = ["erDiagram"]
        if not isinstance(value, list):
            raise ValueError("Expected relations array")
        for left, card, right, rel in value:
            if not all(re.fullmatch("[A-Za-z][A-Za-z0-9_]*", x) for x in [left, right]):
                raise ValueError("Use ASCII entity identifiers")
            if card not in {
                l + "--" + r
                for l in ("||", "|o", "}o", "}|")
                for r in ("||", "o|", "o{", "|{")
            }:
                raise ValueError("Invalid ER cardinality")
            lines.append(f'  {left} {card} {right} : "{label(rel)}"')
        return "\n".join(lines)
    if field in TRIPLES:
        if not isinstance(value, list) or any(
            not isinstance(row, list) or len(row) != 3 for row in value
        ):
            raise ValueError("Expected [from, action, to] rows for " + field)
        edges = [tuple(map(label, row)) for row in value]
    elif k in ("context", "integrations"):
        name = label(a["name"])
        edges = [(label(x), "", name) for x in words(value)]
        if k == "context":
            edges.extend((name, "", label(x)) for x in words(a.get("services")))
    else:
        nodes = [label(n) for n in words(value)]
        edges = [(x, "", y) for x, y in pairwise(nodes)]
    if not edges:
        raise ValueError("Need more detail for " + field)
    ids = {}
    for left, _, right in edges:
        for node in [left, right]:
            if node not in ids:
                ids[node] = "N" + str(len(ids))
    if k == "sequence":
        lines = ["sequenceDiagram"] + [
            f"  participant {i} as {n}" for n, i in ids.items()
        ]
        lines.extend(f"  {ids[x]}->>{ids[y]}: {action}" for x, action, y in edges)
    elif k == "state":
        lines = ["stateDiagram-v2"] + [f'  state "{n}" as {i}' for n, i in ids.items()]
        lines.extend(
            f"  {ids[x]} --> {ids[y]}" + (": " + action if action else "")
            for x, action, y in edges
        )
    else:
        lines = ["flowchart TB"] + [f'  {i}["{n}"]' for n, i in ids.items()]
        lines.extend(
            f"  {ids[x]} -->" + (f'|"{action}"|' if action else "") + " " + ids[y]
            for x, action, y in edges
        )
    return "\n".join(lines)


def select(a, signals):
    suggested = ["context", "journey"]
    if "database" in signals or a.get("relations"):
        suggested.append("data")
    if "api" in signals or a.get("messages"):
        suggested.append("sequence")
    if "sensitive" in signals or a.get("flows") or a.get("privacy"):
        suggested.append("trust")
    for key in (
        "components",
        "state",
        "integrations",
        "deployment",
        "pipeline",
        "network",
        "usecase",
    ):
        if (
            a.get(VIEWS[key][3])
            or a.get(ALIASES.get(key))
            or (key == "deployment" and a.get("deployment"))
        ):
            suggested.append(key)
    mode = a.get("diagrams")
    selected = {"all": list(VIEWS), "none": [], "recommended": suggested}.get(
        str(mode), words(mode)
    )
    requested = dict.fromkeys(selected)
    selected = [key for key in requested if key in VIEWS]
    unsupported = {
        key: "Unsupported diagram type. Describe your custom view or choose a listed ID explicitly."
        for key in requested
        if key not in VIEWS
    }
    missing = unsupported.copy()
    for key in selected:
        try:
            draw(key, a)
        except (ValueError, KeyError, TypeError) as error:
            missing[key] = str(error)
    return {
        "options": {k: v[0] for k, v in VIEWS.items()},
        "questions": {k: v[2] for k, v in VIEWS.items()},
        "unsupported": unsupported,
        "recommended": suggested,
        "selected": selected,
        "missing": missing,
    }


def compare(view, previous, source):
    """Only render a prior source reproducible from its structured interview."""
    if not previous:
        return
    key = view["id"]
    target = previous / "diagrams" / (key + ".mmd")
    plan = previous / "plan.json"
    manifest = previous / "review-manifest.json"
    if any(p.is_symlink() for p in (previous, target.parent, target, plan, manifest)):
        raise ValueError("Refusing linked diagram history")
    if not target.is_file():
        return
    before = draw(key, json.loads(plan.read_text())["answers"]) + "\n"
    digest = hashlib.sha256(before.encode()).hexdigest()
    if target.read_bytes() != before.encode() or (
        manifest.exists()
        and json.loads(manifest.read_text())["hashes"].get(key) != digest
    ):
        raise ValueError("Previous diagram changed outside the interview: " + key)
    if source != before:
        view["previous"] = {
            "source": before,
            "revision": previous.name,
            "diff": "".join(
                unified_diff(
                    before.splitlines(True),
                    source.splitlines(True),
                    "previous",
                    "current",
                )
            ),
        }


def metadata(key, a):
    title, kind, q, _, risk, improve = VIEWS[key]
    review = a.get("reviews", {}).get(key, {})
    return {
        "id": key,
        "title": title,
        "type": kind,
        "question": q,
        "risk": review.get("risk", risk),
        "improve": review.get("improve", improve),
    }


def design_contracts(root, plan):
    """Stable review inputs, independent of renderer availability and snapshot paths."""
    from design_gate import fingerprint

    answers = plan["answers"]
    evidence = plan.get("observed", {}).get("evidence", [])
    contracts = {}
    # A scoped written design is still subject to independent review and approval.
    features = answers.get("features")
    if (answers.get("diagrams") == "none" and isinstance(features, list) and features
            and all(isinstance(f, dict) and f.get("allowed_paths") and f.get("acceptance")
                    for f in features)):
        requirements = {k: answers[k] for k in (
            "goal", "features", "stack", "constraints", "privacy", "data",
            "decisions", "acceptance", "services", "preserve",
        ) if k in answers}
        contract = {
            "id": "specification", "project": fingerprint(str(root.resolve())),
            "observed": evidence, "requirements": requirements,
            "proposed_sha256": fingerprint(requirements),
            "notes": answers.get("reviews", {}).get("specification", {}),
        }
        contracts["specification"] = dict(contract, revision=fingerprint(contract))
    for key in plan["diagrams"]["selected"]:
        if key in plan["diagrams"]["missing"]:
            continue
        kinds = set()
        if key in ("components", "deployment", "pipeline"):
            kinds.update(("technology", "entry_point", "decision"))
        if key in ("context", "components", "sequence", "trust", "integrations"):
            kinds.add("interface")
        if key == "data":
            kinds.add("decision")
        requirements = {
            "goal", "constraints", "acceptance", "preserve", VIEWS[key][3]
        }
        if key in ALIASES:
            requirements.add(ALIASES[key])
        if "interface" in kinds:
            requirements.update(("failure", "services"))
        if key in ("trust", "data", "usecase"):
            requirements.update(("privacy", "data"))
        if kinds:
            requirements.update(("stack", "decisions"))
        source = draw(key, answers) + "\n"
        contract = {
            "id": key,
            "project": fingerprint(str(root.resolve())),
            "observed": [e for e in evidence if e["kind"] in kinds],
            "proposed_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "requirements": {k: answers[k] for k in sorted(requirements) if k in answers},
            "notes": answers.get("reviews", {}).get(key, {}),
        }
        contracts[key] = dict(contract, revision=fingerprint(contract))
    return contracts
