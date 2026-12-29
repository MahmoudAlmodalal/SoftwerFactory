"""Plan one goal, execute bundled capabilities, and hand off advanced work to AgentC."""
import argparse
import base64
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

import agentc
import factory_run
import managers
import planning
import resolver
import studio_board
from customize import check

HERE = Path(__file__).resolve().parent
ASSETS = ("skills.json", "model.js", "view.js", "test.js", "page.html", "mcp.py")
LIMITS = "نسخة محلية لمتصفح واحد وببيانات تجريبية. لا حسابات أو دفع حقيقي أو رسائل أو نشر خارجي."
EXTERNAL = {
    "الحسابات والصلاحيات": "تسجيل|دخول|صلاحيات|login|auth",
    "الإشعارات": "رسائل|إشعار|تذكير|واتس|sms|email|notification",
    "الدفع الحقيقي": "دفع|payment|stripe",
    "النشر": "نشر|استضاف|deploy|hosting",
    "مزامنة البيانات": "مزامن|قاعدة بيانات|database|sync",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    return {key: (HERE / ("factory_" + key)).read_text() for key in ASSETS}


def plan_goal(goal, assets):
    check(isinstance(goal, str) and 0 < len(goal.strip()) <= 4000, "اكتب وصفاً للمشروع")
    goal = goal.strip()
    catalog = json.loads(assets["skills.json"])
    selected = {}

    def include(key):
        if key in selected:
            return
        item = catalog[key]
        for dep in item.get("depends", []):
            include(dep)
        selected[key] = item

    for key, item in catalog.items():
        if re.search(item["match"], goal, re.I):
            include(key)
    if "dashboard" in selected:
        if len(selected) == 1:
            selected.clear()
        else:
            selected["dashboard"]["depends"] = [k for k in selected if k != "dashboard"]
    features = [
        dict(id=k, title=item["title"], acceptance=item["acceptance"],
             skills=["local-" + k], depends=item.get("depends", []),
             allowed_paths=["models/" + k + ".json"])
        for k, item in selected.items()
    ]
    pending = [title for title, pattern in EXTERNAL.items() if re.search(pattern, goal, re.I)]
    if not features:
        pending.append(goal)
    return {
        "goal": goal, "id": digest(agentc.dump([goal, assets, Path(__file__).read_text()]).encode())[:24],
        "limits": LIMITS, "pending": pending,
        "mcp": ["form_schema"] if any("fields" in v for v in selected.values()) else [],
        "board": planning.schedule({"features": features}) if features else {"features": [], "tasks": []},
    }


def skill_files(name, recipe):
    description = recipe["title"]
    return {
        "SKILL.md": f"---\nname: {name}\ndescription: {description}\n---\n"
                    f"Build the form or operation in recipe.json.\n{recipe['acceptance']}\n",
        "recipe.json": agentc.dump(recipe),
    }


def put(folder, name, content):
    path = folder / name
    resolver.check_path(folder, path)
    check(not path.exists() or path.is_file(), "Expected a regular factory file")
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    agentc.put(path, content)


def compile_model(root, server, key, recipe):
    model = {"id": key, **{k: v for k, v in recipe.items() if k != "match"}}
    if "fields" in model:
        result = managers.call_registered(root, server.parent, {
            "tool": "form_schema",
            "argv": ["/usr/bin/python3", "-I", "-S", str(server)],
        }, {"fields": recipe["fields"]})
        check(not result.get("isError"), "Form schema tool failed")
        fields = json.loads(result["content"][0]["text"])
        check([[f["label"], f["type"]] for f in fields] == recipe["fields"], "Schema mismatch")
        model["fields"] = fields
    return model


def js(models, assets):
    return "const models = " + json.dumps(models, ensure_ascii=False).replace("<", "\\u003c") + ";\n" + assets["model.js"]


def verify(node, code, cwd, syntax=False):
    # Only bundled sources and serialized built-in recipes reach Node. Never run project files.
    args = [node, "--check", "-"] if syntax else [node, "-"]
    try:
        run = subprocess.run(args, input=code.encode(), cwd=cwd, env={"HOME": str(cwd)},
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10)
    except subprocess.TimeoutExpired:
        raise ValueError("تجاوز الاختبار المهلة") from None
    check(run.returncode == 0, "فشل اختبار النسخة المحلية: " + run.stderr.decode(errors="replace")[:400])


def build(root, plan, assets, parallel=3):
    with factory_run.session(root, plan) as run:
        return _execute(root, plan, assets, run, parallel)


def _execute(root, plan, assets, run, parallel):
    node = shutil.which("node")
    check(node and not Path(node).resolve().is_relative_to(root), "يلزم تثبيت Node.js خارج المشروع")
    check(plan["board"]["tasks"], "اختر خطة الوكيل لهذا النوع من المشاريع")
    folder = run.folder
    catalog = json.loads(assets["skills.json"])
    models, pins, events = {}, {}, run.events
    with tempfile.TemporaryDirectory(prefix="agentc-build-") as tmp:
        work = Path(tmp)
        server = work / "forms.py"
        server.write_text(assets["mcp.py"])
        pins["form_schema"] = digest(server.read_bytes())

        def worker(task):
            key = task["feature"]
            name = "local-" + key
            package = "skills/" + name
            if task["role"] == "Planner":
                for file, content in skill_files(name, catalog[key]).items():
                    put(folder, package + "/" + file, content)
                pin, files = resolver.snapshot(folder / package)
                check(files == {k: v.encode() for k, v in skill_files(name, catalog[key]).items()},
                      "Unexpected skill contents")
                pins[name] = pin
                status = "installed"
            elif task["role"] == "Developer":
                pin, files = resolver.snapshot(folder / package)
                check(task["skills"] == [name] and pins[name] == pin, "Skill changed")
                recipe = json.loads(files["recipe.json"])
                target = task["allowed_paths"][0]
                path = folder / target
                resolver.check_path(folder, path)
                # Reuse only an exact, previously validated model derived from this bundled recipe.
                expected = {"id": key, **{k: v for k, v in recipe.items() if k != "match"}}
                if "fields" in recipe:
                    from factory_mcp import compile_fields
                    expected["fields"] = compile_fields(recipe["fields"])
                content = agentc.dump(expected)
                if path.is_file() and path.stat().st_size == len(content.encode()) and path.read_bytes() == content.encode():
                    model = expected
                    status = "resumed"
                else:
                    status = "repaired" if path.exists() else "built"
                    for attempt in range(2):
                        try:
                            model = compile_model(root, server, key, recipe)
                            check(agentc.dump(model) == content, "Unexpected model")
                            break
                        except (OSError, ValueError):
                            if attempt:
                                raise
                            run.record(task["id"], "retry")
                    put(folder, target, agentc.dump(model))
                models[key] = model
            else:
                try:
                    verify(node, js([models[key]], assets) + assets["test.js"], work)
                except ValueError:
                    # Rebuild this feature once from the bundled source, then stop on repeat failure.
                    run.record(task["id"], "rebuild")
                    rebuilt = compile_model(root, server, key, catalog[key])
                    check(rebuilt == models[key], "Rebuilt model differs from the reviewed source")
                    verify(node, js([rebuilt], assets) + assets["test.js"], work)
                    models[key] = rebuilt
                status = "passed"
            return status

        run.execute(plan["board"]["tasks"], worker, parallel)
        # Scheduling must never change the order of the delivered screens.
        code = js([models[f["id"]] for f in plan["board"]["features"]], assets)
        tests = code + assets["test.js"]
        script = code + 'const storageKey = "agentc-' + plan["id"] + '";\n' + assets["view.js"]
        verify(node, script, work, syntax=True)
        verify(node, tests, work)
    run.save(phase="packaging")
    page = assets["page.html"].replace("@@SCRIPT@@", script).replace("@@TITLE@@", html.escape(plan["goal"][:100]))
    files = {
        "index.html": page, "test.cjs": tests,
        "README.md": "# تشغيل التطبيق\n\nافتح index.html في المتصفح. شغّل الاختبارات بأمر node test.cjs\n\n" + LIMITS,
        "plan.json": agentc.dump(plan), "tools.lock": agentc.dump(pins),
        "checks.json": agentc.dump(events),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, data in files.items():
            put(folder, filename, data)
            archive.writestr(filename, data)
    bundle = buffer.getvalue()
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
        out.write(bundle)
    os.replace(out.name, folder / "app.zip")
    run.save(sha256=digest(bundle))
    return {"status": "prototype", "folder": str(folder), "events": events, "pins": pins,
            "sha256": digest(bundle), "bundle": base64.b64encode(bundle).decode(), "page": page}


def agent_plan(root, home, plan, install=False):
    """Prepare a normal Studio draft. Installing eligible packages never grants execution."""
    goal = plan["goal"]
    features = [
        {k: f[k] for k in ("id", "title", "acceptance", "depends")}
        for f in plan["board"]["features"]
    ]
    extra = plan["pending"] if features else [
        part.strip() for part in re.split(r"[,،;؛\n]+|\s+and\s+|\s+و\s+", goal, flags=re.I)
        if part.strip()
    ]
    check(len(extra) <= 36, "قسّم الطلب إلى أقل من 37 جزءاً")
    for index, text in enumerate(extra):
        features.append(dict(id=f"feature-{index}", title=text, depends=[],
                             acceptance=f"اختبر {text} بحالتي نجاح وفشل وسجّل النتيجة"))
    check(features, "صف ميزة واحدة على الأقل")
    keys = {f["id"] for f in features}
    for feature in features:
        if feature["title"] == "الدفع الحقيقي" and "checkout" in keys:
            feature["depends"] = ["checkout"]
            feature["acceptance"] = "اختبر النجاح والرفض ومنع تكرار الخصم بحساب اختبار فقط"
        if feature["title"] == "الإشعارات" and "booking" in keys:
            feature["depends"] = ["booking"]
            feature["acceptance"] = "تحقق بمحاكاة من إرسال تذكير واحد وعدم إرساله بعد إلغاء الحجز"
    features.append(dict(id="integration", title="ربط الميزات واختبار رحلة المستخدم",
                         acceptance="ينجح اختبار الرحلة الكاملة مع حفظ البيانات ومعالجة الأخطاء",
                         depends=[f["id"] for f in features]))
    doc = dict(mode="new", name=goal[:70], goal=goal, platforms="ويب",
               stack="HTML, CSS, JavaScript", diagrams="none", languages="العربية",
               routing={"tokens": 6000 * len(features)}, features=features,
               constraints="المطلوب: " + goal + " · لا تنشر أو تتصل بخدمات حقيقية دون تفويض.")
    for feature in features:
        key = feature["id"]
        feature["allowed_paths"] = (["index.html", "app.js", "style.css", "tests/app.test.js"]
                                    if key == "integration" else [f"src/{key}.js", f"tests/{key}.test.js"])
    proposal = agentc.discover(root, doc, False)
    agentc.prepare(proposal, root, home)
    work = proposal["phase2"]
    eligible = [m["id"] for m in work["skills"]["matches"] if m["status"] == "eligible"]
    if install and eligible:
        resolver.install(proposal, root, home, eligible)
        agentc.prepare(proposal, root, home)
        work = proposal["phase2"]
    active = set(work["skills"]["activated"])
    for feature in features:
        # Planning and interview skills are not execution permissions.
        roles = {"Developer", "Test engineer", "Designer", "Accessibility reviewer"}
        if feature["id"] == "integration":
            roles.update(("Architect", "Technical writer", "QA engineer"))
        if feature["id"] in ("contacts", "booking", "checkout") or feature["id"].startswith("feature-"):
            roles.add("Security reviewer")
        feature["skills"] = [entry["id"] for entry in proposal["proposals"]
                             if entry["role"] in roles and entry["id"] in active]
    proposal["design_contracts"] = agentc.design_contracts(root, proposal)
    agentc.schedule(proposal, None)
    tasks = work["backlog"]["tasks"]
    card = {"id": "factory", "tasks": [t["id"] for t in tasks]}
    preview = studio_board._preview({"cards": [card]}, card, tasks)
    doc["studio"] = {"workflow": preview["workflow"]}
    return {"doc": doc, "blockers": preview["blockers"], "questions": proposal["questions"],
            "skills": work["skills"]["matches"], "mcp": work["mcp"]["servers"]}


def request(root, home, action, data):
    assets = sources()
    plan = plan_goal(data.get("goal"), assets)
    if action == "factory.plan":
        return plan
    check(plan["id"] == data.get("id"), "تغيّرت الخطة، راجعها مرة أخرى")
    if action == "factory.status":
        return factory_run.status(root, plan)
    if action == "factory.build":
        return build(root, plan, assets)
    if action == "factory.agents":
        with agentc.project_lock(root):
            return agent_plan(root, home, plan)
    raise ValueError("Unknown factory action")


def cli(args):
    parser = argparse.ArgumentParser(description="Build an offline app or prepare a guarded Studio workflow.")
    parser.add_argument("goal")
    parser.add_argument("--project", type=Path, default=Path.cwd())
    mode = parser.add_mutually_exclusive_group()
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=3)
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--agents", action="store_true", help="Output an editable Studio draft")
    parser.add_argument("--mcp-spec", type=Path, help="Preview a selected external server setup")
    parser.add_argument("--approve-mcp", help="Digest of the reviewed setup")
    parser.add_argument("--install-approved", action="store_true", help="Install eligible skills for --agents")
    opts = parser.parse_args(args)
    check(not opts.install_approved or opts.agents, "Use --install-approved with --agents")
    check(not opts.mcp_spec or opts.agents, "Use --mcp-spec with --agents")
    check(not opts.approve_mcp or opts.mcp_spec, "Missing server specification")
    root = opts.project.resolve(strict=True)
    assets = sources()
    plan = plan_goal(opts.goal, assets)
    if opts.status:
        print(agentc.dump(factory_run.status(root, plan)))
        return
    if plan["board"]["features"] and not (opts.plan or opts.agents):
        result = build(root, plan, assets, opts.parallel)
        del result["bundle"], result["page"]
        result.update(pending=plan["pending"], limits=LIMITS)
        print(agentc.dump(result))
        return
    with agentc.project_lock(root):
        if opts.plan:
            result = plan
        elif opts.agents:
            result = agent_plan(root, Path.home(), plan, opts.install_approved)
            if opts.mcp_spec:
                spec = json.loads(opts.mcp_spec.read_text())
                check(spec.get("name") in {item["server"] for item in result["mcp"]},
                      "Server not selected for this project")
                result["setup"] = managers.setup_mcp(spec, root, Path.home(), opts.approve_mcp)
                if opts.approve_mcp:
                    result["mcp"] = agent_plan(root, Path.home(), plan)["mcp"]
        else:
            result = {"status": "needs-agent", **agent_plan(root, Path.home(), plan)}
    print(agentc.dump(result))
