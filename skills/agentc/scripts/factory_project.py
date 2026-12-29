"""Compile a validated domain description into a standalone local Python project."""
import base64
import hashlib
import io
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from contextlib import closing

import agentc
from customize import check
import factory_delivery
import factory_domain
import factory_planner
import factory_run
import factory_server
import planning

HERE = Path(__file__).resolve().parent
FILES = {"server.py": "factory_server.py", "check.py": "factory_records_checks.py",
         "index.html": "factory_records.html", "app.js": "factory_records.js"}
GUIDE = """# تشغيل مشروع السجلات

يعمل هذا المشروع محلياً باستخدام Python 3.11 أو أحدث وSQLite. فك الضغط في مجلد جديد.
افتح الطرفية داخل المجلد وشغّل الاختبارات ثم الخادم.

```sh
python3 -I check.py
python3 -I server.py
```

افتح العنوان الذي يظهر في الطرفية. انسخ رمز الدور المناسب إلى شاشة الدخول.
يقرأ المشاهد السجلات، ويضيف المحرّر السجلات ويعدّلها، ويستطيع المدير حذفها أيضاً.
لا تحذف سجلاً له بيانات مرتبطة قبل معالجة الارتباطات. تحسب التقارير أعداد السجلات ومتوسطات ومجاميع الحقول الرقمية المتاحة.
تتجدد الرموز عند إعادة تشغيل الخادم. لا تشارك سجل الطرفية. أغلق الخادم باستخدام Ctrl+C.

## حفظ البيانات

ينشئ الخادم data.sqlite3 بجوار server.py، ويحافظ على البيانات عند إعادة التشغيل.
أوقف الخادم قبل نسخ ملف البيانات احتياطياً أو استعادته. عند تغيير مخطط الجداول يلزم
ترحيل صريح للبيانات. لا ترفع ملف البيانات إلى Git أو ترسله ضمن حزمة المشروع.

## حدود النسخة

للتجربة على جهاز موثوق وببيانات غير حساسة. رموز الأدوار مؤقتة ومشتركة لكل دور،
ولا تتضمن حسابات شخصية أو تفويضاً على مستوى كل سجل أو إدارة هوية مؤسسية.
لا تفتح الخادم على الإنترنت. اختبارات check.py تستخدم قاعدة مؤقتة منفصلة.
راجع schema.json للاطلاع على ما تبقى خارج نطاق التطبيق في pending.
"""


def prepare(goal, payload=None):
    check(isinstance(goal, str) and 0 < len(goal.strip()) <= 4000, "Expected a project goal")
    schema = factory_domain.design(factory_planner.positive_intent(goal), payload)
    source = {name: (HERE / path).read_text(encoding="utf-8") for name, path in FILES.items()}
    key = hashlib.sha256(agentc.dump([schema, source, Path(__file__).read_text()]).encode()).hexdigest()[:24]
    features = [
        dict(id=item["id"], title=item["title"], depends=item["depends"],
             allowed_paths=["table-" + item["id"] + ".sql"],
             acceptance="اختبر إنشاء السجلات والعلاقات وقيود التكرار")
        for item in schema["entities"]
    ]
    return {"id": key, "schema": schema, "board": planning.schedule({"features": features})}, source


def _checks(work, files):
    node = shutil.which("node")
    check(node, "Node.js is needed to verify the generated browser code")
    for name, content in files.items():
        (work / name).write_text(content, encoding="utf-8")
    for command in ([node, "--check", "app.js"], ["/usr/bin/python3", "-I", "-B", "check.py"]):
        try:
            result = subprocess.run(command, env={"HOME": str(work), "PATH": "/usr/bin:/bin"},
                                    cwd=work, capture_output=True, timeout=15)
        except subprocess.TimeoutExpired:
            raise ValueError("Generated app verification timed out") from None
        check(not result.returncode, "Verification failed: " + result.stderr.decode(errors="replace")[-600:])


def build(root, plan, source, parallel=3):
    schema = plan["schema"]
    entities = {item["id"]: item for item in schema["entities"]}
    statements = {}
    with factory_run.session(root, plan) as run:
        def worker(task):
            key = task["feature"]
            item = entities[key]
            if task["role"] == "Planner":
                check(set(item["depends"]) <= statements.keys(), "Unbuilt parent table")
                return "planned"
            if task["role"] == "Developer":
                # Never execute SQL read from the project. Compare it to the
                # compiler output and replace drift before packaging.
                statement = factory_server.ddl({"entities": [item]})
                statements[key] = statement
                path = run.folder / task["allowed_paths"][0]
                check(not path.is_symlink(), "Linked SQL file")
                if path.is_file() and path.stat().st_size == len(statement.encode()) and path.read_bytes() == statement.encode():
                    return "resumed"
                state = "repaired" if path.exists() else "generated"
                agentc.put(path, statement)
                return state
            with closing(sqlite3.connect(":memory:")) as db:
                db.execute(statements[key])
                fields = db.execute("PRAGMA table_info(" + factory_server.table(key) + ")").fetchall()
                check([row[1] for row in fields] == ["id", *(f["name"] for f in item["fields"])],
                      "Unexpected table definition")
            return "passed"

        run.execute(plan["board"]["tasks"], worker, parallel)
        files = dict(source)
        files.update({"table-" + key + ".sql": statements[key] for key in entities})
        files.update({
            "schema.json": agentc.dump(schema),
            "schema.sql": "".join(statements[key] for key in entities),
            "README.md": GUIDE,
            "checks.json": agentc.dump(run.events),
        })
        with tempfile.TemporaryDirectory(prefix="factory-verify-") as tmp:
            _checks(Path(tmp), files)
        run.save(phase="packaging")
        files["SHA256SUMS"] = factory_delivery.manifest(files)
        files[".gitignore"] = "data.sqlite3*\n__pycache__/\n"
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
            for name, content in files.items():
                out.writestr(name, content)
                destination = run.folder / name
                check(not destination.is_symlink(), "Unexpected linked destination")
                agentc.put(destination, content)
        data = archive.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        with tempfile.NamedTemporaryFile(dir=run.folder, delete=False) as staged:
            staged.write(data)
        os.replace(staged.name, run.folder / "project.zip")
        run.save(sha256=digest)
        return dict(status="complete", id=plan["id"], folder=str(run.folder),
                    events=run.events, pending=schema["pending"], sha256=digest,
                    bundle=base64.b64encode(data).decode())


def request(root, action, data):
    plan, source = prepare(data.get("goal"))
    if action == "factory.records.plan":
        return plan
    check(action == "factory.records.build" and data.get("id") == plan["id"],
          "راجع المخطط المحدّث قبل البناء")
    return build(root, plan, source)


def cli(root, opts):
    payload = None
    if opts.domain_spec:
        check(opts.domain_spec.is_file() and opts.domain_spec.stat().st_size <= 65536, "Invalid schema file")
        payload = opts.domain_spec.read_text()
    elif opts.ollama:
        from factory_model import generate_domain
        check(not (opts.status or opts.history), "Use --domain-spec schema.json for prior generated designs")
        check(0 < len(opts.goal.strip()) <= 4000, "Expected a project goal")
        payload = generate_domain(opts.ollama, opts.goal)
    plan, source = prepare(opts.goal, payload)
    if opts.plan:
        return plan
    if opts.status:
        return factory_run.status(root, plan)
    if opts.history:
        return factory_run.history(root, plan)
    result = build(root, plan, source, opts.parallel)
    del result["bundle"]
    return result
