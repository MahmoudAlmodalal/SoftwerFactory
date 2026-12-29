"""Pure, bounded relational design for record apps. No code or permissions from a model."""

import json
import re

from factory_forms import _label, _object, _require


INSTRUCTION = """Design an offline record app in the user's language. Return only JSON.
{"title":"Repairs","entities":[
{"id":"clients","title":"Clients","fields":[{"name":"name","label":"Name","type":"text","required":true}]},
{"id":"jobs","title":"Jobs","fields":[{"name":"client","label":"Client","type":"reference","ref":"clients"},{"name":"day","label":"Day","type":"date"}],"unique":[["client","day"]]}],
"reports":[{"id":"job_report","title":"Job report","entity":"jobs"}]}
Use 1 to 12 entities and 1 to 16 fields each. Use lowercase ASCII names starting
with a letter and containing only letters, digits and underscores, 32 characters maximum.
Avoid SQL keywords. The database supplies id. Use text, number, date or reference.
Only references include ref. Required defaults to true. Prefer a text name field first.
Avoid circular references. Optional unique is a list of groups of required field names.
Optional reports refer to an entity. Use short titles and labels with letters, digits and spaces only.
No other keys, roles, code, credentials, data, file paths, markup, commands or external actions."""

ROLES = ("admin", "editor", "viewer")
_NAME = re.compile("[a-z][a-z0-9_]{0,31}")
_RESERVED = set("""
id rowid oid users sessions credentials passwords password secret token tokens constructor prototype
add after all alter analyze and as asc attach autoincrement before begin between by cascade case
cast check collate column commit conflict constraint create cross current current_date current_time
current_timestamp database default deferrable deferred delete desc detach distinct do drop each else
end escape except exclude exclusive exists explain fail filter first following for foreign from full
generated glob group groups having if ignore immediate in index indexed initially inner insert
instead intersect into is isnull join key last left like limit match natural no not nothing notnull
null nulls of offset on or order others outer over partition plan pragma preceding primary query
raise range recursive references regexp reindex release rename replace restrict returning right
rollback row rows savepoint select set table temp temporary then ties to transaction trigger
unbounded union unique update using vacuum values view virtual when where window with without
""".split())


def _identifier(value):
    _require(type(value) is str and _NAME.fullmatch(value) and value not in _RESERVED
             and not value.startswith("sqlite_"), "Use a safe lowercase identifier")
    return value


def _keys(row, allowed):
    _require(type(row) is dict and row.keys() <= set(allowed.split()), "Unknown schema properties")


def _list(rows, maximum, minimum=0):
    _require(type(rows) is list and minimum <= len(rows) <= maximum, "Invalid list length")
    return rows


def _entity(item):
    _keys(item, "id title fields unique depends")
    key = _identifier(item.get("id"))
    fields, refs, labels = {}, [], set()
    for row in _list(item.get("fields"), 16, 1):
        _keys(row, "name label type required ref")
        name = _identifier(row.get("name"))
        label = _label(row.get("label"), 48)
        _require(name not in fields and label.casefold() not in labels, "Duplicate field")
        labels.add(label.casefold())
        kind, required = row.get("type"), row.get("required", True)
        _require(kind in ("text", "number", "date", "reference") and type(required) is bool,
                 "Invalid field type or required flag")
        fields[name] = dict(name=name, label=label, type=kind, required=required)
        if kind == "reference":
            ref = _identifier(row.get("ref"))
            fields[name]["ref"] = ref
            if ref not in refs:
                refs.append(ref)
        else:
            _require("ref" not in row, "Only reference fields may have a target")
    _require(item.get("depends", refs) == refs, "Dependencies must match references")
    unique = []
    for group in _list(item.get("unique", []), 8):
        names = [_identifier(x) for x in _list(group, len(fields), 1)]
        _require(len(set(names)) == len(names)
                 and all(n in fields and fields[n]["required"] for n in names)
                 and not any(set(names) == set(other) for other in unique), "Invalid unique key")
        unique.append(names)
    return dict(id=key, title=_label(item.get("title"), 72), fields=list(fields.values()),
                unique=unique, depends=refs)


def _validate(payload):
    if type(payload) is str:
        _require(len(payload) <= 65536 and len(payload.encode()) <= 65536, "Schema too large")
        try:
            payload = json.loads(payload, object_pairs_hook=_object)
        except RecursionError as exc:
            raise ValueError("Schema nested too deeply") from exc
    _keys(payload, "title entities reports roles pending")
    _require(payload.get("roles", list(ROLES)) == list(ROLES), "Roles are fixed by the server")
    entities, titles = {}, set()
    for item in _list(payload.get("entities"), 12, 1):
        row = _entity(item)
        _require(row["id"] not in entities and row["title"].casefold() not in titles,
                 "Duplicate entity")
        entities[row["id"]] = row
        titles.add(row["title"].casefold())
    ordered = {}
    while len(ordered) < len(entities):
        batch = {k: e for k, e in entities.items()
                 if k not in ordered and set(e["depends"]) <= ordered.keys()}
        _require(batch, "Missing or circular entity reference")
        ordered.update(batch)
    reports = {}
    for report in _list(payload.get("reports", []), 12):
        _keys(report, "id title entity")
        key = _identifier(report.get("id"))
        target = _identifier(report.get("entity"))
        _require(key not in reports and key not in entities and target in entities,
                 "Invalid report name or source")
        reports[key] = dict(id=key, title=_label(report.get("title"), 72), entity=target)
    return dict(title=_label(payload.get("title"), 72), entities=list(ordered.values()),
                reports=list(reports.values()), roles=list(ROLES),
                pending=[_label(p, 100) for p in _list(payload.get("pending", []), 16)])


# Fields are (name, Arabic label, optional type). @ names denote references.
# The graph closes over these references when the user requests just one capability.
_NAME_CODE = [("name", "الاسم"), ("code", "الرمز")]
_DATE = ("date", "التاريخ", "date")
_CATALOG = {
    "students": ("الطلاب", _NAME_CODE, ["code"]),
    "teachers": ("المدرسون", _NAME_CODE, ["code"]),
    "attendance": ("الحضور", [("student", "الطالب", "@students"), _DATE, ("status", "الحالة")],
                   ["student", "date"]),
    "exams": ("الامتحانات", [("title", "العنوان"), ("teacher", "المدرس", "@teachers"), _DATE],
              ["title", "teacher", "date"]),
    "results": ("النتائج", [("student", "الطالب", "@students"), ("exam", "الامتحان", "@exams"),
                           ("score", "الدرجة", "number")], ["student", "exam"]),
    "members": ("الأعضاء", _NAME_CODE, ["code"]),
    "books": ("الكتب", [("title", "العنوان"), ("author", "المؤلف"), ("code", "رمز النسخة")], ["code"]),
    "loans": ("الإعارات", [("book", "الكتاب", "@books"), ("member", "العضو", "@members"),
                          _DATE, ("due", "تاريخ الاستحقاق", "date")], ["book", "date"]),
    "patients": ("المراجعون", _NAME_CODE, ["code"]),
    "doctors": ("الأطباء", _NAME_CODE, ["code"]),
    "appointments": ("المواعيد", [("patient", "المراجع", "@patients"), ("doctor", "الطبيب", "@doctors"),
                                  _DATE, ("slot", "الوقت")], ["doctor", "date", "slot"]),
    "customers": ("العملاء", _NAME_CODE, ["code"]),
    "products": ("المنتجات", [*_NAME_CODE, ("price", "السعر", "number")], ["code"]),
    "stock": ("المخزون", [("product", "المنتج", "@products"), ("location", "الموقع"),
                          ("quantity", "الكمية", "number")], ["product", "location"]),
    "orders": ("الطلبات", [("code", "رقم الطلب"), ("customer", "العميل", "@customers"),
                          ("product", "المنتج", "@products"), ("quantity", "الكمية", "number"), _DATE],
               ["code"]),
    "invoices": ("الفواتير", [("code", "رقم الفاتورة"), ("customer", "العميل", "@customers"),
                              _DATE, ("amount", "القيمة", "number")], ["code"]),
    "projects": ("المشاريع", _NAME_CODE, ["code"]),
    "tasks": ("المهام", [("title", "العنوان"), ("project", "المشروع", "@projects"),
                         ("status", "الحالة")], ["project", "title"]),
    "expenses": ("المصروفات", [("category", "البند"), ("amount", "المبلغ", "number"), _DATE], []),
}

_RULES = (
    (r"مدرسة|مدارس|تعليم|\bschools?\b", "students teachers"),
    (r"طلاب|تلاميذ|طلبة|\bstudents?\b", "students"),
    (r"مدرسين|مدرسون|معلمين|معلمون|\bteachers?\b", "teachers"),
    (r"حضور|غياب|\battendance\b", "attendance"),
    (r"امتحان|اختبارات|نتائج|درجات|\b(?:exams?|grades?|quizzes)\b", "results"),
    (r"مكتب[ةه]|إعار|استعار|\b(?:library|libraries|loans?)\b", "loans"),
    (r"كتب|\bbooks?\b", "books"),
    (r"عياد|مستشفى|حجز|حجوزات|مواعيد|\b(?:clinic|appointments?|bookings?)\b", "appointments"),
    (r"عملاء|زبائن|\b(?:customers?|clients?|crm)\b", "customers"),
    (r"منتجات|\bproducts?\b", "products"),
    (r"مخزون|مستودع|\b(?:inventory|warehouse|stock)\b", "stock"),
    (r"طلبات|متجر|مبيعات|\b(?:orders?|store|shop|sales)\b", "orders"),
    (r"فاتورة|فواتير|\binvoices?\b", "invoices"),
    (r"مشاريع|مشروعات|\bprojects?\b", "projects"),
    (r"مهام|\btasks?\b", "tasks"),
    (r"مصاريف|مصروف|نفقات|\bexpenses?\b", "expenses"),
)


def _suggest(goal):
    selected = set()

    def include(name):
        if name in selected:
            return
        selected.add(name)
        for _, _, *kind in _CATALOG[name][1]:
            if kind and kind[0].startswith("@"):
                include(kind[0][1:])

    for pattern, names in _RULES:
        if re.search(pattern, goal, re.I):
            for name in names.split():
                include(name)
    _require(selected, "صف السجلات المطلوبة أو أرفق مخطط بيانات مخصصاً")
    arabic = bool(re.search("[ء-ي]", goal))
    reports = bool(re.search(r"تقارير|تقرير|إحصا|لوحة|\b(?:reports?|dashboard)\b", goal, re.I))
    title = "إدارة السجلات" if arabic else "Record manager"
    for group, ar, en in (
        ("students teachers attendance exams results", "إدارة المدرسة", "School records"),
        ("members books loans", "إدارة المكتبة", "Library records"),
        ("patients doctors appointments", "إدارة المواعيد", "Clinic appointments"),
        ("customers products stock orders invoices", "إدارة المبيعات والمخزون", "Sales and stock"),
        ("projects tasks expenses", "إدارة المشاريع والمصروفات", "Projects and expenses"),
    ):
        if selected <= set(group.split()):
            title = ar if arabic else en
            break
    result = dict(title=title, entities=[], reports=[])
    for name, (title, definitions, unique) in _CATALOG.items():
        if name not in selected:
            continue
        fields = []
        for key, label, *types in definitions:
            kind = types[0] if types else "text"
            field = dict(name=key, label=label if arabic else key.title(), type=kind)
            if kind.startswith("@"):
                field.update(type="reference", ref=kind[1:])
            fields.append(field)
        title = title if arabic else name.title()
        result["entities"].append(dict(id=name, title=title, fields=fields,
                                       unique=[unique] if unique else []))
        if reports:
            heading = "تقرير " + title if arabic else title + " report"
            result["reports"].append(dict(id=name + "_report", title=heading, entity=name))
    return result


def design(goal, payload=None):
    """Compile either a natural language goal or an optional untrusted JSON proposal."""
    _require(type(goal) is str and 0 < len(goal.strip()) <= 4000, "Describe the application")
    schema = _validate(_suggest(goal) if payload is None else payload)
    for pattern, reason in (
        (r"دفع|\bpayments?\b", "تحصيل المدفوعات"),
        (r"رسائل|تذكير|شعار|\b(?:notifications?|sms|email)\b", "الإشعارات الخارجية"),
        (r"نشر|استضاف|\b(?:deploy|hosting)\b", "النشر الخارجي"),
    ):
        if re.search(pattern, goal, re.I) and reason not in schema["pending"]:
            schema["pending"].append(reason)
    _list(schema["pending"], 16)
    return schema
