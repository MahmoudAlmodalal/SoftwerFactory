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
import factory_forms
import factory_delivery
import factory_capabilities
import factory_planner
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


def sources(forms=None):
    assets = {key: (HERE / ("factory_" + key)).read_text() for key in ASSETS}
    if forms is not None:
        assets["skills.json"] = agentc.dump(factory_forms.recipes(forms))
    return assets


def plan_goal(goal, assets):
    check(isinstance(goal, str) and 0 < len(goal.strip()) <= 4000, "اكتب وصفاً للمشروع")
    goal = goal.strip()
    catalog = json.loads(assets["skills.json"])
    text = goal if all(k.startswith("custom-") for k in catalog) else factory_planner.positive_intent(goal)
    selected = {}

    def include(key):
        if key in selected:
            return
        item = catalog[key]
        for dep in item.get("depends", []):
            include(dep)
        selected[key] = item

    for key, item in catalog.items():
        if key == "checkout" and not any(
            re.search(catalog[k]["match"], text, re.I) for k in ("catalog", "cart")
        ):
            continue
        if re.search(item["match"], text, re.I):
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
    pending = [title for title, pattern in EXTERNAL.items() if re.search(pattern, text, re.I)]
    if not features:
        pending.append(goal)
    else:
        for key, (pattern, title, _, _) in factory_planner.RULES.items():
            if key not in selected and title not in pending and re.search(pattern, text, re.I):
                pending.append(title)
        patterns = [item["match"] for item in selected.values()]
        patterns.extend(row[0] for row in factory_planner.RULES.values())
        for clause in factory_planner.TERMS.split(text):
            part = clause.strip()
            if part and part not in pending and not any(re.search(p, part, re.I) for p in patterns):
                pending.append(part)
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
        "plan.json": agentc.dump(plan), "tools.lock": agentc.dump(pins),
        "checks.json": agentc.dump(events),
    }
    if all(key.startswith("custom-") for key in models):
        files["forms.json"] = agentc.dump({"forms": [
            {k: v for k, v in recipe.items() if k in ("fields", "title", "unique", "sum")}
            for recipe in catalog.values()
        ]})
    files.update(factory_delivery.extra_files(plan, models, events, pins))
    files["SHA256SUMS"] = factory_delivery.manifest(files)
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


def agent_plan(root, home, plan, install=False, *, mode="balanced", payload=None, routing=None):
    """Generate a Studio proposal. Installation does not authorize execution."""
    goal = plan["goal"]
    if payload is None:
        features = factory_planner.draft(goal, plan["board"]["features"], plan["pending"])
    else:
        features = factory_planner.validate_plan(payload)
    brief = factory_planner.brief(goal, features)
    prefs = {"tokens": 6000 * len(features), **(routing or {})}
    doc = dict(mode="new", name=goal[:70], goal=goal, platforms="ويب",
               stack="HTML, CSS, JavaScript", diagrams="none", languages="العربية",
               routing=prefs, features=features,
               constraints="المطلوب: " + goal + " · لا تنشر أو تتصل بخدمات حقيقية دون تفويض.")
    proposal = agentc.discover(root, doc, False)
    agentc.prepare(proposal, root, home)
    info = factory_capabilities.select(features, proposal, mode)
    if install and info["installable"]:
        resolver.install(proposal, root, home, info["installable"])
        agentc.prepare(proposal, root, home)
        info = factory_capabilities.select(features, proposal, mode)
    doc["routing"] = info["team"]["routing"]
    for feature in features:
        feature["skills"] = info["assignments"][feature["id"]]["skills"]
    # Refresh the pins, design revision and routing after any installation.
    proposal = agentc.discover(root, doc, False)
    agentc.prepare(proposal, root, home)
    work = proposal["phase2"]
    agentc.schedule(proposal, None)
    preview = projection(proposal)
    doc["studio"] = {"workflow": preview["workflow"]}
    return {"doc": doc, "capabilities": info, "brief": brief, "blockers": preview["blockers"], "questions": proposal["questions"],
            "skills": work["skills"]["matches"], "mcp": work["mcp"]["servers"]}


def projection(proposal):
    """Recompute generated nodes from the same reviewed inputs used for planning."""
    work = proposal["phase2"]
    tasks = work["backlog"]["tasks"]
    check(tasks, "أضف ميزة واحدة على الأقل")
    card = {"id": "factory", "tasks": [t["id"] for t in tasks]}
    preview = studio_board._preview({"cards": [card]}, card, tasks)
    graph = preview["workflow"]
    graph.update(parallel=3, budget=work["team"]["token_limit"] or 0, factoryVersion=1)
    answers = proposal["answers"]
    requirements = {key: value for key, value in answers.items()
                    if key not in {"studio", "routing", "features", "constraints", "reviews"}}
    for node in graph["nodes"]:
        if node["kind"] == "agent":
            node["prompt"] += "\nProject requirements: " + json.dumps(
                requirements, ensure_ascii=False, sort_keys=True)
            node["literalPrompt"] = True
    return preview


def request(root, home, action, data):
    if action.startswith("factory.records."):
        import factory_project
        return factory_project.request(root, action, data)
    check(action != "factory.agents" or data.get("forms") is None, "Custom forms are for offline builds")
    assets = sources(data.get("forms"))
    plan = plan_goal(data.get("goal"), assets)
    if action == "factory.plan":
        return plan
    check(plan["id"] == data.get("id"), "تغيّرت الخطة، راجعها مرة أخرى")
    if action == "factory.history":
        return factory_run.history(root, plan)
    if action == "factory.status":
        return factory_run.status(root, plan)
    if action == "factory.build":
        return build(root, plan, assets)
    if action == "factory.agents":
        with agentc.project_lock(root):
            return agent_plan(root, home, plan, mode=data.get("mode", "balanced"),
                              routing=data.get("saved", {}).get("routing"))
    raise ValueError("Unknown factory action")


def cli(args):
    parser = argparse.ArgumentParser(description="Build an offline app or prepare a guarded Studio workflow.")
    parser.add_argument("goal")
    parser.add_argument("--project", type=Path, default=Path.cwd())
    mode = parser.add_mutually_exclusive_group()
    parser.add_argument("--fullstack", action="store_true", help="Generate a standalone local Python + SQLite app")
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=3)
    mode.add_argument("--history", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--agents", action="store_true", help="Output an editable Studio draft")
    parser.add_argument("--mode", choices=factory_capabilities.MODES, default="balanced")
    parser.add_argument("--tokens", type=int, help="Total agent token ceiling")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--ollama", metavar="MODEL", help="Plan with an installed local model")
    source.add_argument("--domain-spec", type=Path, help="Validated relational schema for --fullstack")
    source.add_argument("--forms", type=Path, help="Compile a validated JSON form specification")
    source.add_argument("--generate-forms", metavar="MODEL", help="Design forms with a local Ollama model")
    source.add_argument("--features", type=Path, help="Import and validate a model-produced feature plan")
    parser.add_argument("--mcp-spec", type=Path, help="Preview a selected external server setup")
    parser.add_argument("--approve-mcp", help="Digest of the reviewed setup")
    parser.add_argument("--install-approved", action="store_true", help="Install eligible skills for --agents")
    provision = parser.add_mutually_exclusive_group()
    provision.add_argument("--provision", action="store_true", help="Preview trusted local tools for --agents")
    provision.add_argument("--apply-provision", action="store_true", help="Prepare selected pre-approved local tools")
    opts = parser.parse_args(args)
    if opts.provision or opts.apply_provision:
        check(opts.agents and not (opts.install_approved or opts.mcp_spec),
              "Use --agents with one provisioning option")
    check(not opts.install_approved or opts.agents, "Use --install-approved with --agents")
    check(not opts.mcp_spec or opts.agents, "Use --mcp-spec with --agents")
    check(not opts.approve_mcp or opts.mcp_spec, "Missing server specification")
    check(opts.fullstack or not opts.domain_spec, "Use --domain-spec with --fullstack")
    if opts.fullstack:
        import factory_project
        check(not (opts.agents or opts.forms or opts.features or opts.generate_forms or opts.tokens is not None
                   or opts.mode != "balanced"), "Fullstack builds accept --domain-spec or --ollama")
        print(agentc.dump(factory_project.cli(opts.project.resolve(strict=True), opts)))
        return
    check(opts.agents or not (opts.ollama or opts.features or opts.tokens is not None or opts.mode != "balanced"),
          "Planning options require --agents")
    check(opts.tokens is None or opts.tokens > 0, "Expected a positive token ceiling")
    check(not opts.mcp_spec or opts.mode != "local", "External servers disabled in local mode")
    check(not opts.agents or not (opts.forms or opts.generate_forms), "Use --forms outside --agents")
    check(not opts.generate_forms or not (opts.history or opts.status), "Use --forms to inspect saved definitions")
    root = opts.project.resolve(strict=True)
    if opts.forms:
        check(opts.forms.is_file() and opts.forms.stat().st_size <= 65536, "Expected a small forms file")
        assets = sources(opts.forms.read_text())
    else:
        assets = sources()
    if opts.generate_forms:
        from factory_model import generate_forms
        check(0 < len(opts.goal.strip()) <= 4000, "Describe your project")
        assets["skills.json"] = agentc.dump(generate_forms(opts.generate_forms, opts.goal.strip()))
    plan = plan_goal(opts.goal, assets)
    payload = None
    if opts.ollama:
        from factory_model import generate
        payload = generate(opts.ollama, plan["goal"])
    elif opts.features:
        check(opts.features.is_file() and opts.features.stat().st_size <= 262144, "Expected a small plan file")
        payload = opts.features.read_text()
    routing = {"tokens": opts.tokens} if opts.tokens else {}
    if opts.history:
        print(agentc.dump(factory_run.history(root, plan)))
        return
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
            kwargs = dict(mode=opts.mode, payload=payload, routing=routing)
            result = agent_plan(root, Path.home(), plan, opts.install_approved, **kwargs)
            if opts.provision or opts.apply_provision:
                from factory_provision import provision
                prepared = provision(root, Path.home(), result["capabilities"], apply=opts.apply_provision)
                if opts.apply_provision:
                    result = agent_plan(root, Path.home(), plan, **kwargs)
                result["provision"] = prepared
            if opts.mcp_spec:
                spec = json.loads(opts.mcp_spec.read_text())
                check(spec.get("name") in {item["server"] for item in result["mcp"]},
                      "Server not selected for this project")
                result["setup"] = managers.setup_mcp(spec, root, Path.home(), opts.approve_mcp)
                if opts.approve_mcp:
                    result["mcp"] = agent_plan(root, Path.home(), plan, **kwargs)["mcp"]
        else:
            result = {"status": "needs-agent", **agent_plan(root, Path.home(), plan)}
    print(agentc.dump(result))
