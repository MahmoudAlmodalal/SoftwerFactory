"""Pure validation and compilation of declarative offline forms."""
import hashlib
import json
import unicodedata


INSTRUCTION = """Design a small offline record-keeping app. Return one JSON object only.
Example: {"forms":[{"title":"Supplies","fields":[["Product","text"],["Cost","number"]],"unique":[0],"sum":1}]}
Use the user's language for titles and labels. Return 1 to 8 distinct forms.
Each form needs a title and 1 to 12 required fields as [label,type] pairs.
Use short names starting with a letter, only letters, digits and ordinary spaces.
Limit titles to 72 characters and labels to 48. Do not repeat labels in a form.
Types are exactly text, number (nonnegative amounts), tel or datetime-local.
Optional unique is a nonempty array of distinct zero-based field indices for one composite key.
Optional sum is the zero-based index of one number field. Omit unused options.
Include only the properties above. No IDs, code, paths, markup, credentials, sensitive data, or external actions."""

_TYPES = ("text", "number", "tel", "datetime-local")
_YAML_SCALARS = {"true", "false", "yes", "no", "on", "off", "null"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _object(pairs):
    result = {}
    for k, v in pairs:
        _require(k not in result, "Duplicate form JSON property")
        result[k] = v
    return result


def _label(value, limit):
    # The title is also written unquoted to SKILL.md front matter. In particular
    # reject YAML syntax, non-space separators, bidi overrides and implicit scalars.
    _require(type(value) is str and 0 < len(value) <= limit, "Invalid name length")
    value = unicodedata.normalize("NFC", value)
    _require(value[0].isalpha() and value.casefold() not in _YAML_SCALARS
             and not value.endswith(" ") and "  " not in value
             and all(c == " " or c.isalpha() or c.isdecimal()
                     or "\u064b" <= c <= "\u065f" or c == "\u0670" for c in value),
             "Use a plain name starting with a letter")
    return value


def _index(index, fields):
    return type(index) is int and 0 <= index < len(fields)


def _recipe(form):
    _require(type(form) is dict and form.keys() <= {"title", "fields", "unique", "sum"},
             "Unknown form properties")
    title = _label(form.get("title"), 72)
    rows = form.get("fields")
    _require(type(rows) is list and 1 <= len(rows) <= 12, "Expected 1–12 fields")
    labels = set()
    fields = []
    for pair in rows:
        _require(type(pair) is list and len(pair) == 2 and pair[1] in _TYPES,
                 "Expected a field label and supported type")
        name = _label(pair[0], 48)
        _require(name.casefold() not in labels, "Duplicate field label")
        labels.add(name.casefold())
        fields.append([name, pair[1]])

    recipe = {"title": title, "fields": fields, "match": ".+"}
    checks = ["اختبر إضافة سجل مكتمل ورفض الحقول الفارغة ثم حذف السجل"]
    if any(kind == "number" for _, kind in fields):
        checks.append("ارفض المبالغ السالبة")
    if "unique" in form:
        indices = form["unique"]
        _require(type(indices) is list and 1 <= len(indices) <= len(fields)
                 and all(_index(i, fields) for i in indices) and len(set(indices)) == len(indices),
                 "Expected distinct field indices")
        recipe["unique"] = sorted(indices)
        checks.append("امنع تكرار مجموعة القيم المحددة")
    if "sum" in form:
        column = form["sum"]
        _require(_index(column, fields) and fields[column][1] == "number",
                 "Select a numeric field to total")
        recipe["sum"] = column
        checks.append("راجع مجموع حقل " + fields[column][0] + " بعد الإضافة والحذف")
    recipe["acceptance"] = "، ".join(checks)
    return recipe


def recipes(payload):
    """Return canonical, bounded recipes. Callers own the goal, scope and execution policy."""
    if type(payload) is str:
        _require(len(payload) <= 65536 and len(payload.encode("utf-8")) <= 65536,
                 "Form response too large")
        try:
            payload = json.loads(payload, object_pairs_hook=_object)
        except RecursionError as exc:
            raise ValueError("Form response nested too deeply") from exc
    _require(type(payload) is dict and payload.keys() == {"forms"}, "Expected only forms")
    forms = payload["forms"]
    _require(type(forms) is list and 1 <= len(forms) <= 8, "Expected 1–8 forms")
    titles = set()
    result = {}
    for form in forms:
        recipe = _recipe(form)
        title = recipe["title"].casefold()
        _require(title not in titles, "Duplicate form title")
        titles.add(title)
        canonical = json.dumps(recipe, sort_keys=True, separators=(",", ":")).encode("ascii")
        key = "custom-" + hashlib.sha256(canonical).hexdigest()[:16]
        _require(key not in result, "Duplicate form ID")
        result[key] = recipe
    return result
