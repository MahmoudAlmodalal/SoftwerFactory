"""Traceable planning deliverables. No network calls, model calls or approvals."""

import hashlib
import json
import re
from pathlib import PurePosixPath

from design_gate import fingerprint
from resolver import task_pins


def schedule(a):
    features = a.get("features") or a.get("goal")
    if isinstance(features, str):
        features = [features]
    if not isinstance(features, list) or not features:
        raise ValueError("Provide goal or features to plan")
    backlog = {}
    for raw in features:
        f = {"title": raw} if isinstance(raw, str) else raw
        if (
            not isinstance(f, dict)
            or not isinstance(f.get("title"), str)
            or not f["title"].strip()
        ):
            raise ValueError("Each feature needs a title")
        key = f.get(
            "id", "F-" + hashlib.sha256(f["title"].strip().encode()).hexdigest()[:12]
        )
        deps = f.get("depends", [])
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", key)
            or key in backlog
        ):
            raise ValueError("Feature ID invalid or repeated")
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            raise ValueError("Use a list of dependency IDs")
        for field in ("skills", "views"):
            values = f.get(field, [])
            if not isinstance(values, list) or any(
                not isinstance(x, str) or not x.strip() for x in values
            ) or len(values) != len(set(values)):
                raise ValueError("Expected unique names for " + field)
        paths = f.get("allowed_paths", [])
        if not isinstance(paths, list) or any(
            not isinstance(x, str)
            or not x.strip()
            or PurePosixPath(x).is_absolute()
            or {"..", ".git", ".agentc", ".agentc-data"} & set(PurePosixPath(x).parts)
            or str(PurePosixPath(x)) != x
            or "\\" in x
            or x == "."
            for x in paths
        ):
            raise ValueError("Expected project relative paths")
        backlog[key] = {
            "deferred": bool(f.get("deferred")),
            "allowed_paths": paths,
            "skills": f.get("skills", []),
            "views": f.get("views"),
            "id": key,
            "title": f["title"],
            "epic": f.get("epic") or a.get("goal") or a.get("name") or f["title"],
            "acceptance": f.get("acceptance")
            or (a.get("acceptance") if len(features) == 1 else None),
            "depends": deps,
        }
    deferred = [f for f in backlog.values() if f["deferred"]]
    backlog = {k: f for k, f in backlog.items() if not f["deferred"]}
    done = set()
    tasks = []
    wave = 0
    while len(done) < len(backlog):
        batch = [
            f for k, f in backlog.items() if k not in done and set(f["depends"]) <= done
        ]
        if not batch:
            raise ValueError(
                "Unknown dependency or cycle: " + ", ".join(sorted(set(backlog) - done))
            )
        wave += 1
        for f in batch:
            key = f["id"]
            f["wave"] = wave
            previous = [d + "-review" for d in f["depends"]]
            for step, role, action in [
                ("spec", "Planner", "حدّد اختبارات قبول مستقلة"),
                ("build", "Developer", "نفّذ الميزة واختبارات الوحدة"),
                ("review", "Reviewer", "راجع المتطلبات والكود وأدلة القبول"),
            ]:
                tid = key + "-" + step
                tasks.append(
                    {
                        "id": tid,
                        "feature": key,
                        "role": role,
                        "objective": action + " — " + f["title"],
                        "depends": previous,
                        "acceptance": f["acceptance"],
                        "status": "draft",
                        "allowed_paths": f["allowed_paths"] if step == "build" else [],
                        "skills": f["skills"] if step == "build" else [],
                        "constraints": a.get("constraints"),
                        "artifacts": {
                            "spec": ["acceptance-reference"],
                            "build": ["diff", "test-results"],
                            "review": ["gate-report"],
                        }[step],
                    }
                )
                previous = [tid]
            done.add(key)
    return {
        "features": sorted(backlog.values(), key=lambda f: f["wave"]),
        "tasks": tasks,
        "deferred": deferred,
    }


def impact(before, after):
    def indexed(a):
        if not a.get("features") and not a.get("goal"):
            return {}
        return {
            f["id"]: {k: v for k, v in f.items() if k != "wave"}
            for f in schedule(a)["features"]
        }

    old, new = indexed(before), indexed(after)
    changed = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
    global_changes = [
        key
        for key in (
            "stack",
            "platforms",
            "constraints",
            "privacy",
            "components",
            "relations",
            "acceptance",
        )
        if before.get(key) != after.get(key)
    ]
    if global_changes:
        changed.update(new)
    for k, f in new.items():
        if changed.intersection(f["depends"]):
            changed.add(k)
    return {
        "affected": sorted(changed),
        "preserved": sorted(new.keys() - changed),
        "contract_changes": global_changes,
        "recheck": ["budget", "timeline", "interfaces", "tests"] if changed else [],
    }


def review(plan, board):
    a = plan["answers"]
    findings = []

    def add(key, evidence, fix, views=()):
        findings.append(
            {"id": key, "evidence": evidence, "improvement": fix, "views": list(views)}
        )

    if plan["questions"]:
        add(
            "requirements",
            ", ".join(plan["questions"]),
            "أكمل الإجابات المفتوحة أو وثّق سبب استبعادها.",
        )
    for f in board["features"]:
        if not f["acceptance"]:
            add(
                "acceptance-" + f["id"],
                f["title"],
                "حدّد نتيجة قابلة للقياس لهذه الميزة.",
            )
    if "sensitive" in plan["signals"] and not a.get("flows"):
        add(
            "privacy",
            "لا توجد تدفقات موثقة للبيانات الحساسة",
            "حدّد المرسل والمستلم والبيانات المسموحة.",
            ["trust"],
        )
    if a.get("services") and not a.get("failure"):
        add(
            "external-failure",
            str(a["services"]),
            "حدّد سلوك انقطاع التكامل وإعادة المحاولة دون تكرار الأثر.",
            ["integrations", "sequence"],
        )
    if a.get("hosts") and not a.get("rollback"):
        add(
            "rollback",
            "بيئة نشر بلا خطة استعادة",
            "حدّد النسخة التي نرجع إليها وكيفية التحقق من سلامة البيانات.",
            ["deployment"],
        )
    for field, view in [
        ("edges", "components"),
        ("transitions", "state"),
        ("steps", "journey"),
    ]:
        edges = a.get(field, [])
        nodes = {}
        for x, _, y in edges:
            nodes.setdefault(x, set()).add(y)
            nodes.setdefault(y, set()).add(x)
        if nodes:
            pending = [next(iter(nodes))]
            seen = set()
            while pending:
                node = pending.pop()
                if node not in seen:
                    seen.add(node)
                    pending.extend(nodes[node] - seen)
            if len(seen) < len(nodes):
                add(
                    "disconnected-" + field,
                    ", ".join(sorted(set(nodes) - seen)),
                    "تحقق من المسارات المنفصلة أو وثّق سبب فصلها.",
                    [view],
                )
    for item in plan["diagrams"]["missing"]:
        add(
            "incomplete-" + item,
            plan["diagrams"]["missing"][item],
            "استكمل حقائق الرسم أو غيّر الاختيار.",
            [item],
        )
    return findings


def feedback(path, previous):
    manifest = json.loads((previous / "review-manifest.json").read_text())
    payload = json.loads(path.read_text())
    if not payload.get("revision") or payload["revision"] != manifest["revision"]:
        raise ValueError("Feedback belongs to another architecture revision")
    seen = set()
    items = payload.get("report")
    if not isinstance(items, list) or not items:
        raise ValueError("Empty feedback")
    for row in items:
        key = row["id"]
        if (
            key not in manifest["hashes"]
            or key in seen
            or not re.fullmatch("[a-z-]+", key)
        ):
            raise ValueError("Unexpected feedback diagram")
        digest = hashlib.sha256(
            (previous / "diagrams" / (key + ".mmd")).read_bytes()
        ).hexdigest()
        if digest != row["hash"] or digest != manifest["hashes"][key]:
            raise ValueError("Diagram changed since feedback")
        seen.add(key)
    return items


def save(out, plan, work, previous, notes):
    a = plan["answers"]
    board = work["backlog"]

    def write(name, rows):
        (out / name).write_text("\n".join(rows) + "\n")

    def data(name, value):
        write(name, [json.dumps(value, ensure_ascii=False, indent=2)])

    data("phase2.json", work)
    data("tasks.json", board["tasks"])
    write(
        "PRD.md",
        [
            "# " + a["name"],
            "",
            "مسودة للمراجعة",
            "",
            *[
                f"- **{k}** — {a.get(k) or 'غير محدد'}"
                for k in (
                    "goal",
                    "users",
                    "platforms",
                    "languages",
                    "stack",
                    "constraints",
                    "data",
                    "privacy",
                    "acceptance",
                    "preserve",
                )
            ],
            "",
            "## النسخة الأولى · MVP",
            *[
                f"- {f['id']} · {f['title']} — {f['acceptance'] or 'يتطلب معيار قبول'}"
                for f in board["features"]
            ],
            "",
            "## مؤجل",
            *[f"- {f['id']} · {f['title']}" for f in board.get("deferred", [])],
            "## أسئلة متبقية",
            *["- " + q for q in plan["questions"].values()],
        ],
    )
    roadmap = [
        "# خطة الإصدارات",
        "",
        "المراحل مرتبة حسب الاعتماديات. يلزم اعتماد الخطة قبل التنفيذ.",
    ]
    epics = {}
    for f in board["features"]:
        epics.setdefault(f["epic"], []).append(f["id"])
    for title, ids in epics.items():
        roadmap.append(f"- {title} · {', '.join(ids)}")
    wave = 0
    for f in board["features"]:
        if f["wave"] != wave:
            wave = f["wave"]
            roadmap.extend(["", f"## المرحلة {wave}"])
        roadmap.append(f"### {f['id']} · {f['title']}")
        roadmap.append("يعتمد على " + (", ".join(f["depends"]) or "لا شيء"))
        roadmap.extend(
            f"- [ ] {t['id']} · {t['role']} · {t['objective']} · {t['tool'] or 'لم يحدّد'} · {t['token_ceiling'] or 'بلا تقدير'}"
            for t in board["tasks"]
            if t["feature"] == f["id"]
        )
    if "budget" in board:
        roadmap.extend(["", "## توزيع الرموز", ""])
        roadmap.extend(f"- {key} · {val}" for key, val in board["budget"].items())
    write("roadmap.md", roadmap)
    lines = [
        "# مراجعة المعمارية",
        "",
        "فحص قواعد آلي، والقرار البشري ما زال مطلوباً.",
        "",
    ]
    lines.extend(
        f"- **{f['id']}** · {f['evidence']} — {f['improvement']}"
        for f in work["findings"]
    )
    if not work["findings"]:
        lines.append("لم تظهر ملاحظات ضمن القواعد المطبقة.")
    if previous:
        old = json.loads((previous / "plan.json").read_text())["answers"]
        data("impact.json", plan["impact"] if "impact" in plan else impact(old, a))
        changed = [k for k in sorted(set(old) | set(a)) if old.get(k) != a.get(k)]

        def diagrams(folder):
            return {
                p.stem: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (folder / "diagrams").glob("*.mmd")
            }

        before, after = diagrams(previous), diagrams(out)
        delta = [
            k for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k)
        ]
        lines.extend(
            [
                "",
                "## مقارنة مع " + previous.name,
                "- حقول تغيّرت · " + (", ".join(changed) or "لا تغيير"),
                "- رسومات تغيّرت · " + (", ".join(delta) or "لا تغيير"),
            ]
        )
    if notes:
        lines.extend(["", "## ملاحظات النسخة السابقة"])
        lines.extend(f"- {n['id']} · {n['status']} · {n['note']}" for n in notes)
        data("previous-feedback.json", notes)
    write("architecture-review.md", lines)
    write(
        "team.md",
        [
            "# الفريق المقترح",
            "",
            *[
                f"- {r['role']} · {r['tool'] or 'غير متوفر'}"
                + (f" ({work['team']['models'][r['tool']]})" if r["tool"] in work["team"].get("models", {}) else "")
                + f" · {r['session']} · {', '.join(r['skills'])}"
                for r in work["team"]["roles"]
            ],
            "",
            "## التكاملات",
            *[f"- {m['server']} · {m['status']}" for m in work["mcp"]["servers"]],
            "",
            "## المهارات",
            *[f"- {s['id']} · {s['status']}" for s in work["skills"]["matches"]],
            "",
            "## طلبات تجهيز التخصصات",
            *[f"- {r['category']} · {r['query']}" for r in work["skills"]["requests"]],
        ],
    )
    with (out / "brief.md").open("a") as fp:
        fp.write(
            "\n[المتطلبات](PRD.md) · [الخطة](roadmap.md) · [الفريق](team.md) · [المراجعة](architecture-review.md)\n"
        )


def bind(plan, previous):
    """Fingerprint task inputs and dependency revisions before any approval."""
    work = plan["phase2"]
    board = work["backlog"]
    features = {f["id"]: f for f in board["features"]}
    designs = plan["design_contracts"]
    tasks = board["tasks"]
    versions = {}
    totals = {"Planner": 0, "Developer": 0, "Reviewer": 0, "repairs": 0}
    for t in tasks:
        f = features[t["feature"]]
        names = f["views"] if f["views"] is not None else list(designs)
        t["views"] = {key: designs[key]["revision"] for key in names if key in designs}
        blockers = [field for field in ("acceptance", "tool", "token_ceiling") if not t[field]]
        if plan["questions"] or plan.get("deferred"):
            blockers.append("requirements")
        if not names or set(names) - designs.keys():
            blockers.append("views")
        if any(not c["decision"] for c in plan.get("observed", {}).get("conflicts", [])):
            blockers.append("conflict")
        if t["role"] == "Developer" and not t["allowed_paths"]:
            blockers.append("allowed_paths")
        t["skill_pins"] = task_pins(work["skills"], t["skills"])
        if set(t["skills"]) - t["skill_pins"].keys():
            blockers.append("skills")
        t["blockers"] = blockers
        t["status"] = "draft" if blockers else "pending-approval"
        t["revision"] = versions[t["id"]] = fingerprint({
            "task": t, "dependencies": [versions[k] for k in t["depends"]],
            "domain_decisions": plan.get("domain_pack", {}).get("decisions", {}),
            **({"custom": plan["studio"]["requirements"]} if plan.get("studio", {}).get("requirements") else {}),
            "stack": plan["stack"], "platforms": plan["answers"].get("platforms"),
            "constraints": {k: plan["answers"].get(k) for k in
                            ("privacy", "decisions", "languages", "domain", "preserve")},
        })
        totals[t["role"]] += (t["token_ceiling"] or 0) - t["repair_reserve"]
        totals["repairs"] += t["repair_reserve"]
    board["budget"] = totals
    board["revision"] = fingerprint(versions)
    if not previous:
        return
    history = previous / "plan.json"
    if history.is_symlink():
        raise ValueError("Refusing linked plan history")
    old = json.loads(history.read_text())
    prior = old.get("phase2", {}).get("backlog", {})
    old_versions = {t["id"]: t.get("revision") for t in prior.get("tasks", [])}
    report = impact(old["answers"], plan["answers"])
    changed = {t["feature"] for t in tasks if old_versions.get(t["id"]) != t["revision"]}
    changed.update(set(report["affected"]) - features.keys())
    report.update(
        affected=sorted(changed),
        preserved=sorted(features.keys() - changed),
        recheck=["budget", "timeline", "interfaces", "tests"] if changed else [],
        tests=[f["id"] + "-review" for f in features.values() if f["id"] in changed],
        design_changes=sorted(k for k in set(designs) | set(old.get("design_contracts", {}))
                              if designs.get(k) != old.get("design_contracts", {}).get(k)),
        budget_before=prior.get("budget"), budget_after=totals,
        waves_before={f["id"]: f["wave"] for f in prior.get("features", [])},
        waves_after={k: f["wave"] for k, f in features.items()},
    )
    plan["impact"] = report
