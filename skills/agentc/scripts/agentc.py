"""Project-local AgentC interview and architecture previews."""

import argparse
import contextlib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

# A normal host invocation must leave the checked installation unchanged.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import customize
import managers
import planning
import plugins
import resolver
import yaml
from adopt import inspect_project, reconcile
from diagrams import compare, design_contracts, draw, metadata, select
from interview import BASE, FOLLOW, analyze, unresolved

ROOT = Path(__file__).resolve().parents[3]
CACHE = Path.home() / ".cache"
ARCH = ROOT / "docs/architecture"
FIELDS = (
    plugins.DOMAIN_FIELDS
    | set(BASE)
    | {v[0] for v in FOLLOW.values()}
    | {
        "features",
        "services",
        "deployment",
        "categories",
        "tags",
        "preserve",
        "components",
        "journey",
        "states",
        "edges",
        "steps",
        "transitions",
        "messages",
        "flows",
        "hosts",
        "relations",
        "diagrams",
        "reviews",
        "actions",
        "links",
        "pipeline",
        "rollback",
        "routing",
        "conversation_language",
        "experience",
        "budget",
        "research",
        "autonomy",
        "deferred",
        "decisions",
    }
)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def put(path, data):
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def preview(a):
    entries = yaml.safe_load((ROOT / "catalog.yaml").read_text())["entries"]
    custom = isinstance(a, dict) and "studio" in a
    if custom:
        a, config, info = customize.derive(a, FIELDS, entries)
    elif not isinstance(a, dict) or set(a) - FIELDS:
        raise ValueError(
            "Check interview field names: "
            + str(set(a) - FIELDS if isinstance(a, dict) else "expected object")
        )
    if "name" in a and not isinstance(a["name"], str):
        raise ValueError("Expected a project name")
    plan = analyze(a, entries, config["signals"] if custom else None)
    if a.get("domain"):
        plan["domain_pack"] = plugins.domain_pack(a)
        pack = plan["domain_pack"]
        pack["decisions"] = {}
        for key, question in pack["questions"].items():
            # The commerce pack and the generic shop prompt ask the same question.
            alias = "stock" if key == "commerce_stock" else key
            if alias != key:
                plan["questions"].pop(alias, None)
            answer = a.get(key, a.get(alias))
            if unresolved(answer):
                pack["decisions"][key] = None
                if {key, alias}.isdisjoint(plan["deferred"]):
                    plan["questions"][key] = question
            else:
                pack["decisions"][key] = answer
    plan["diagrams"] = select(a, plan["signals"])
    plan["answers"] = a
    plan["stack"] = a.get("stack", {})
    if custom:
        customize.finish(plan, config, info, entries)
    return plan


def render(out):
    browsers = sorted(
        (CACHE / "ms-playwright").glob(
            "chromium_headless_shell-*/*/chrome-headless-shell"
        )
    )
    exe = (
        os.getenv("AGENTC_CHROMIUM")
        or shutil.which("chromium")
        or (str(browsers[-1]) if browsers else "")
    )
    if not exe or not shutil.which("node"):
        return "Chromium or Node unavailable. Mermaid files retained."
    env = os.environ.copy()
    env.setdefault("NODE_PATH", str(CACHE / "agentc-tools/node_modules"))
    try:
        result = subprocess.run(
            ["node", str(ARCH / "render.cjs"), exe, str(out)],
            env=env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "Renderer timed out. Mermaid files retained."
    if result.returncode:
        return result.stderr[:700] or "Rendering failed"


def generate(folder, plan, previous=None):
    a = plan["answers"]
    choices = plan["diagrams"]
    if not a.get("name") or not a.get("diagrams") or choices["missing"]:
        raise ValueError(
            "Set name and diagrams, then resolve missing diagram facts before generating."
        )
    if "design_contracts" not in plan:
        plan["design_contracts"] = design_contracts(folder, plan)
    out = Path(mkdtemp(prefix="revision-", dir=folder))
    labels = {
        "name": "الاسم",
        "mode": "نوع العمل",
        "goal": "الهدف",
        "users": "المستخدمون",
        "platforms": "المنصات",
        "stack": "التقنيات",
        "languages": "اللغات",
        "constraints": "القيود",
        "acceptance": "معايير القبول",
        "services": "التكاملات",
        "diagrams": "المخططات",
        "steps": "الخطوات",
        "journey": "الرحلة",
        "conflict": "التعارض",
        "privacy": "الخصوصية",
        "data": "البيانات",
        "components": "المكونات",
        "states": "الحالات",
        "relations": "العلاقات",
        "messages": "تسلسل الرسائل",
        "flows": "تدفق البيانات",
        "hosts": "النشر",
        "links": "الشبكة",
        "actions": "حالات الاستخدام",
        "pipeline": "مسار التسليم",
        "offline": "العمل دون اتصال",
        "preserve": "سلوك نحافظ عليه",
    }
    language = "en" if a.get("conversation_language") == "en" else "ar"
    for key, requirement in plan.get("studio", {}).get("requirements", {}).items():
        question = requirement["question"]
        labels[key] = question.get(language) or question.get("ar") or question["en"]
    lines = ["# " + a["name"], "", "## ملخص المشروع", ""]
    for k, v in a.items():
        if k == "features" and isinstance(v, list):
            v = [item.get("title") if isinstance(item, dict) else item for item in v]
        value = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        if isinstance(v, list) and v:
            value = "، ".join(
                " → ".join(map(str, x)) if isinstance(x, list) else str(x) for x in v
            )
        lines.append(f"- **{labels.get(k, k)}** — {value}")
    if plan.get("domain_pack"):
        pack = plan["domain_pack"]
        lines.extend(["", "## اختبارات المجال المقترحة", ""])
        lines.extend(f"- {item}" for item in pack["acceptance"])
        if pack["expert_review"]:
            lines.append("- تتطلب مراجعة مختص")
        for key, decision in pack["decisions"].items():
            lines.append(f"- {pack['questions'][key]} · {decision or 'غير محسوم'}")
    if plan.get("observed"):
        observed = plan["observed"]
        lines.extend(["", "## الواقع المرصود ومصادره", ""])
        for fact in observed["evidence"] + observed["constraints"]:
            lines.append(f"- {fact['value']} · {fact['source']}")
        for item in observed["conflicts"]:
            lines.append(f"- {item['reason']} · {item['decision'] or 'غير محسوم'}")
    lines.extend(["", "## مهارات وأدوات مرشحة دون تفعيل", ""])
    lines.extend(
        f"- {i['id']} — {i['responsibility']} ({i['reason']})"
        for i in plan["proposals"]
    )
    lines.extend(
        ["", "## أسئلة مفتوحة", "", *["- " + q for q in plan["questions"].values()]]
    )
    lines.extend(["", "## تخصصات تحتاج تغطية", "", ", ".join(plan["gaps"]) or "—"])
    (out / "plan.json").write_text(dump(plan))
    if choices["selected"]:
        lines.extend(["", "## المخططات المقترحة وأدلة النظام القائم", ""])
        for key, contract in plan["design_contracts"].items():
            sources = sorted({e["source"] for e in contract["observed"]})
            lines.append(f"- {key} · {', '.join(sources) or 'بدون دليل مرصود'}")
        target = out / "diagrams"
        target.mkdir()
        views = []
        for key in choices["selected"]:
            (target / (key + ".mmd")).write_text(draw(key, a) + "\n")
            view = metadata(key, a)
            contract = plan["design_contracts"][key]
            view.update(revision=contract["revision"], basis="proposed",
                        observed=contract["observed"])
            relevant = [
                f
                for f in plan.get("phase2", {}).get("findings", [])
                if key in f["views"]
            ]
            if relevant and key not in a.get("reviews", {}):
                view.update(
                    risk=relevant[0]["evidence"], improve=relevant[0]["improvement"]
                )
            compare(view, previous, (target / (key + ".mmd")).read_text())
            views.append(view)
        (out / "views.json").write_text(dump(views))
        error = render(out)
        if error:
            plan["render_error"] = error
        else:
            plan["gallery"] = str(out / "index.html")
            lines.extend(["", "[مراجعة المعمارية](index.html)"])
    (out / "brief.md").write_text("\n".join(lines) + "\n")
    plan["revision"] = str(out)


@contextlib.contextmanager
def project_lock(root):
    fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def normalize(answers):
    inactive = (
        plugins.DOMAIN_FIELDS - {"domain"} - set(plugins.domain_questions(answers))
    )
    for field in inactive:
        answers.pop(field, None)
    if "deferred" in answers:
        answers["deferred"] = [
            k for k in answers["deferred"] if k not in inactive and unresolved(answers.get(k))
        ]


def discover(root, values, existing):
    plan = preview(values)
    if existing and values.get("mode") != "new":
        reconcile(plan, inspect_project(root))
    plan["design_contracts"] = design_contracts(root, plan)
    return plan


def prepare(plan, root, home):
    plan["phase2"] = {
        "skills": resolver.resolve(plan, root, home),
        "team": customize.team(plan, home),
        "mcp": managers.integrations(plan, home, root),
    }


def previous_revision(folder):
    previous = None
    last = folder / "last-revision"
    if last.is_file() and not last.is_symlink():
        candidate = folder / last.read_text().strip()
        if (
            candidate.parent == folder
            and candidate.name.startswith("revision-")
            and candidate.is_dir()
            and not candidate.is_symlink()
        ):
            previous = candidate
    return previous


def schedule(plan, previous):
    answers = plan["answers"]
    work = plan["phase2"]
    work["backlog"] = (
        planning.schedule(answers)
        if answers.get("features") or answers.get("goal")
        else {"features": [], "tasks": []}
    )
    work["findings"] = planning.review(plan, work["backlog"])
    managers.assign(work)
    planning.bind(plan, previous)


START_MENU = """AgentC · مصنع البرمجيات

ابدأ من هنا:
  ./agentc studio            افتح اللوحة في المتصفح (الأسهل)
  ./agentc doctor            افحص ما هو مثبّت وما ينقص
  ./agentc --project مجلد-مشروعك --interview
                             أجب عن أسئلة مشروعك هنا في الطرفية

للتفاصيل: README.md
لكل الخيارات: ./agentc --help
"""


def main():
    command = sys.argv[1:2]
    if not command and sys.stdin.isatty() and sys.stdout.isatty():
        # A person typing the bare command gets a short menu. Agents and
        # scripts, which never run on a terminal, keep the JSON preview.
        print(START_MENU, end="")
        return 0
    if command == ["pilot"]:
        import pilot
        sys.exit(pilot.main(sys.argv[2:]))
    if command == ["demo"]:
        import pilot_delivery
        sys.exit(pilot_delivery.main(sys.argv[2:]))
    if command == ["guard"]:
        import guard_check
        sys.exit(guard_check.main(sys.argv[2:]))
    if command in (["doctor"], ["qualify"]) or sys.argv[1:3] == ["release", "status"]:
        if not (ROOT / "qualify.py").is_file():
            sys.exit("شغّل هذا الأمر من نسخة المصنع الكاملة")
        sys.path.insert(0, str(ROOT))
        import qualify
        sys.exit(qualify.cli(sys.argv[1:]))
    if command in (["hosts"], ["run"], ["resume"]):
        import host_cli
        sys.exit(host_cli.main(sys.argv[1:]))
    if command in (["github"], ["quality"]):
        import quality_cli
        sys.exit(quality_cli.main(sys.argv[1:]))
    if command == ["benchmark"]:
        import benchmark_cli
        sys.exit(benchmark_cli.main(sys.argv[1:]))
    if sys.argv[1:2] == ["release"]:
        from operations import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["broker"]:
        from broker import cli
        return cli(sys.argv[2:])
    if command in (["studio"], ["config"], ["templates"]):
        import studio_api
        sys.exit(studio_api.cli(sys.argv[1:]))
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Factory commands: doctor | demo | pilot | guard rehearse | hosts configure/status/select/probe | run | resume | github status | "
               "quality verify | benchmark run/report | qualify | release status/rehearse/inspect | "
               "broker | studio | config | templates. Use COMMAND --help for details.",
    )
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--input", help="JSON answers file, or - for stdin")
    parser.add_argument(
        "--request", help="Route a project request in Arabic or English"
    )
    parser.add_argument(
        "--diagrams", help="recommended, all, none or comma-separated IDs"
    )
    parser.add_argument("--preview-plan", action="store_true", help="Read-only task and impact preview")
    parser.add_argument("--save", action="store_true")
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Generate the full phase-two planning package",
    )
    parser.add_argument(
        "--feedback", type=Path, help="Review JSON from the latest generated gallery"
    )
    parser.add_argument(
        "--install", help="Install explicitly selected externally approved skill IDs"
    )
    parser.add_argument(
        "--probe-mcp",
        help="Start one explicitly authorized local stdio MCP server for a handshake",
    )
    parser.add_argument(
        "--interview",
        action="store_true",
        help="Interactive Arabic interview with autosave",
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Save answers and create a fresh review revision",
    )
    parser.add_argument("--search", help="Look up a named technology in local skills")
    parser.add_argument(
        "--online",
        action="store_true",
        help="Also query GitHub with the explicit search term",
    )
    parser.add_argument(
        "--evaluate", type=Path, help="Compare controlled results against a baseline"
    )
    parser.add_argument("--update", help="Explicitly upgrade pinned skill IDs")
    parser.add_argument("--setup-mcp", type=Path)
    parser.add_argument("--approve-setup")
    parser.add_argument("--choose-connector", type=Path)
    parser.add_argument("--author-skill", type=Path)
    parser.add_argument("--verify-skill")
    parser.add_argument("--agent", action="append", metavar="HOST[:MODEL]",
                        help="Choose planning agents in order. Repeat for alternatives. Use --save to persist.")
    args = parser.parse_args()
    if args.preview_plan and any((args.generate, args.save, args.install, args.interview,
                                  args.plan, args.feedback, args.update, args.author_skill,
                                  args.probe_mcp, args.setup_mcp, args.online)):
        parser.error("--preview-plan cannot be combined with actions")
    root = args.project.resolve(strict=True)
    home = Path.home()
    if args.author_skill:
        draft = json.loads(args.author_skill.read_text())
        print(
            dump(
                resolver.author(
                    root,
                    home,
                    draft["name"],
                    draft["description"],
                    draft["instructions"],
                )
            )
        )
        return
    if args.setup_mcp:
        print(
            dump(
                managers.setup_mcp(
                    json.loads(args.setup_mcp.read_text()),
                    root,
                    home,
                    args.approve_setup,
                )
            )
        )
        return
    if args.choose_connector:
        data = json.loads(args.choose_connector.read_text())
        print(dump(managers.choose_connector(data["operation"], data["candidates"])))
        return
    if args.update:
        if args.install:
            parser.error("Choose update or install")
        args.install = args.update
    if args.evaluate:
        print(dump(resolver.evaluate(json.loads(args.evaluate.read_text()))))
        return
    if args.online and not args.search:
        parser.error("--online requires an explicit --search term")
    if args.search:
        print(dump(resolver.search(args.search, home, args.online)))
        return
    if args.probe_mcp:
        print(dump(managers.probe(args.probe_mcp, root, home)))
        return
    writing = args.save or args.generate or args.plan or args.feedback or args.interview
    with project_lock(root) if writing and not args.interview else contextlib.nullcontext():
        run_interview(args, root, home, parser)


def run_interview(args, root, home, parser):
    folder = root / ".agentc" / "discovery"
    state = folder / "answers.json"
    if any(p.is_symlink() for p in (folder.parent, folder, state)):
        raise ValueError("Refusing symlinked discovery storage")
    initial = state.read_text() if state.exists() else None
    answers = json.loads(initial) if initial is not None else {}

    def check_interview():
        if state.is_symlink() or (state.read_text() if state.exists() else None) != initial:
            raise ValueError("Answers changed during the interview. Reload before continuing.")
    if args.verify_skill:
        print(
            dump(resolver.verify(root, home, args.verify_skill, answers.get("stack")))
        )
        return
    existing = any(
        p.name not in {".git", ".agentc", ".agents", ".claude"} for p in root.iterdir()
    )
    menu = (["resume"] if answers else []) + (
        ["existing", "feature", "repair", "review", "migrate"] if existing else ["new"]
    )
    if args.request:
        intent = next(
            (
                mode
                for mode, pattern in [
                    ("resume", "استكمل|كمل|resume|continue"),
                    ("repair", "أصلح|اصلح|مشكلة|fix|repair"),
                    ("review", "راجع|مراجعة|review"),
                    ("migrate", "ترحيل|migrat"),
                    ("feature", "أضف|اضف|إضافة|add feature"),
                    ("existing", "استلم|قائم|adopt|existing"),
                ]
                if re.search(pattern, args.request, re.IGNORECASE)
            ),
            "existing" if existing else "new",
        )
        if intent != "resume":
            answers.update(mode=intent, goal=args.request)
    if args.input:
        patch = (
            json.load(sys.stdin)
            if args.input == "-"
            else json.loads(Path(args.input).read_text())
        )
        if not isinstance(patch, dict):
            raise ValueError("Expected JSON object")
        answers.update(patch)
    if args.agent:
        from host_cli import agent_choice
        try:
            choices = [agent_choice(value) for value in args.agent]
        except argparse.ArgumentTypeError as exc:
            parser.error(str(exc))
        allowed = [name for name, _ in choices]
        if len(set(allowed)) != len(allowed):
            parser.error("Choose one model per planning agent")
        routing = answers.get("routing", {})
        answers["routing"] = dict(allowed=allowed, models={k: v for k, v in choices if v},
                                  **{k: routing[k] for k in ("tokens", "unavailable") if k in routing})
    normalize(answers)
    if args.diagrams:
        answers["diagrams"] = args.diagrams

    def project_preview(values):
        result = discover(root, values, existing)
        customize.validate_models(result, home, values.get("studio", {}))
        return result

    if args.interview:
        import wizard
        project_preview(answers)

        def save_round():
            nonlocal initial
            with project_lock(root):
                check_interview()
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                initial = dump(answers)
                put(state, initial)

        args.generate = wizard.run(answers, project_preview, save_round)
        args.save = True
    if args.feedback:
        args.plan = True
    plan = project_preview(answers)
    plan["menu"] = menu
    if args.plan:
        args.generate = True
        if (root / ".agentc/plugins.lock").is_file() and hasattr(plugins, "active_components"):
            plan["extensions"] = plugins.active_components(root)
    previous = None
    notes = []
    if args.generate or args.install or args.preview_plan:
        prepare(plan, root, home)
    if args.install:
        if not state.is_file() or args.generate or args.input or args.interview:
            raise ValueError("Install separately against the saved brief")
        names = [x.strip() for x in args.install.split(",")]
        options = {"update": True} if args.update else {}
        print(dump({"installed": resolver.install(plan, root, home, names, **options)}))
        return
    if args.generate or args.preview_plan:
        previous = previous_revision(folder)
        if args.feedback:
            if not previous or not (previous / "review-manifest.json").is_file():
                raise ValueError("Generate a gallery first")
            notes = planning.feedback(args.feedback, previous)
        schedule(plan, previous)
    if args.generate or args.save:
        with project_lock(root) if args.interview else contextlib.nullcontext():
            if args.interview:
                check_interview()
            save_project(folder, plan, answers, previous, notes, args.generate)
    if args.interview:
        print(plan.get("gallery") or plan.get("revision") or state)
        if plan.get("render_error"):
            print(plan["render_error"])
    else:
        print(dump(plan))


def save_project(folder, plan, answers, previous=None, notes=None, create_revision=False):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if create_revision:
        generate(folder, plan, previous)
        out = Path(plan["revision"])
        planning.save(out, plan, plan["phase2"], previous, notes or [])
        put(folder / "last-revision", out.name)
    if answers is not None:
        put(folder / "answers.json", dump(answers))
    put(folder / "latest.json", dump(plan))


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        OSError,
        TypeError,
        AttributeError,
        KeyError,
        yaml.YAMLError,
    ) as exc:
        sys.exit("AgentC: " + str(exc))
