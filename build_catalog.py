"""Build the offline gallery and dated coverage report with Python 3 and PyYAML."""

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
DIMENSIONS = ("platform", "language", "framework", "version", "environment")
SUPPORT = {"planning": "تخطيط فقط", "execution": "تنفيذ مثبت", "gap": "فجوة"}


def validate(items):
    taxonomy = (ROOT / "docs/catalog.md").read_text()
    categories = set(re.findall(r"^\| ([a-z-]+) \|", taxonomy, re.MULTILINE))
    if categories != {i["category"] for i in items}:
        raise ValueError("Catalog categories must match docs/catalog.md")
    seen, approved = set(), set()
    for item in items:
        name, status = item["id"], item["status"]
        if name in seen:
            raise ValueError(f"Duplicate id: {name}")
        seen.add(name)
        if status not in {
            "discovered",
            "candidate",
            "verified",
            "approved",
            "alternative",
            "rejected",
            "missing",
        }:
            raise ValueError(f"Invalid status: {name}")
        if item["source"] and not item["source"].startswith("https://github.com/"):
            raise ValueError(f"Invalid source: {name}")
        target = item.get("target", {})
        if not isinstance(target, dict) or any(
            k not in DIMENSIONS or not isinstance(v, str) or not v.strip()
            for k, v in target.items()
        ):
            raise ValueError(f"Invalid target: {name}")
        item["support"] = "gap" if status in {"missing", "rejected"} else "planning"
        if status in {"verified", "approved"}:
            evidence = item.get("evidence") or ""
            path = (ROOT / evidence).resolve()
            if (
                not {"platform", "version", "environment"} <= target.keys()
                or not re.fullmatch(r"[a-zA-Z0-9_./-]+", evidence)
                or Path(evidence).is_absolute()
                or ".." in Path(evidence).parts
                or ROOT not in path.parents
                or not path.is_file()
                or not path.stat().st_size
            ):
                raise ValueError(f"Missing test scope or evidence: {name}")
            item["support"] = "execution"
        if status == "approved":
            key = (
                item["responsibility"],
                json.dumps([target, item["compatibility"]], sort_keys=True),
            )
            if key in approved or not all(
                item[f] for f in ("commit", "license", "risk")
            ):
                raise ValueError(f"Duplicate or incomplete approval: {name}")
            approved.add(key)
    return len(categories)


def report(items, reviewed, count):
    totals = Counter(i["support"] for i in items)
    lines = [
        "# مصفوفة الدعم وتقرير الفجوات",
        "",
        f"{reviewed} · [السجل](../catalog.yaml) · [واجهة البحث](../catalog.html) · [منهج التقييم والبدائل](catalog.md)",
        "",
        f"الأقسام {count} · المدخلات {len(items)} · "
        + " · ".join(f"{label} {totals[key]}" for key, label in SUPPORT.items()),
        "",
        "كل نطاق دون دليل تنفيذ يحتاج إلى تحقق. الشرطة تعني أن القيمة غير محددة. الاختبارات مقترحة.",
        "",
        "| القسم | المسؤولية | المكوّن | الحالة | المنصة | اللغة | الإطار | الإصدار | البيئة | الدعم | الدليل | الاختبار المقترح |",
        "|---" * 12 + "|",
    ]
    for item in items:
        evidence = (
            f"[نتيجة](../{item['evidence']})" if item["support"] == "execution" else "—"
        )
        fields = [
            item["category"],
            item["responsibility"],
            item["id"],
            item["status"],
            *(item.get("target", {}).get(k, "—") for k in DIMENSIONS),
            SUPPORT[item["support"]],
            evidence,
            item["proposed_test"],
        ]
        lines.append(
            "| "
            + " | ".join(v.replace("|", r"\|").replace("\n", " ") for v in fields)
            + " |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    catalog = yaml.safe_load((ROOT / "catalog.yaml").read_text())
    reviewed = date.fromisoformat(str(catalog["reviewed_on"]))
    items = catalog["entries"]
    count = validate(items)
    template = (ROOT / "catalog.template.html").read_text()
    data = json.dumps(items, sort_keys=True, ensure_ascii=False).replace("<", r"\u003c")
    (ROOT / "catalog.html").write_text(template.replace("__DATA__", data))
    (ROOT / "docs/catalog-report.md").write_text(report(items, reviewed, count))
    print(count, "categories", Counter(i["status"] for i in items))
