from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
from factory_domain import design


SCHOOL = "نظام مدرسة فيه طلاب ومدرسين وحضور وامتحانات وتقارير وصلاحيات"


def simple():
    return {"id": "rooms", "title": "Rooms", "fields": [
        {"name": "name", "label": "Name", "type": "text"},
        {"name": "day", "label": "Day", "type": "date"},
    ]}


class Domain(unittest.TestCase):
    def test_school_is_a_connected_design_in_both_languages(self):
        for goal in (SCHOOL, "School students teachers attendance exams reports and roles"):
            schema = design(goal)
            tables = {e["id"]: e for e in schema["entities"]}
            self.assertEqual(list(tables), ["students", "teachers", "attendance", "exams", "results"])
            self.assertEqual(tables["results"]["depends"], ["students", "exams"])
            self.assertEqual(tables["exams"]["depends"], ["teachers"])
            self.assertEqual(tables["attendance"]["unique"], [["student", "date"]])
            self.assertEqual({r["entity"] for r in schema["reports"]}, set(tables))
            self.assertEqual(schema["roles"], ["admin", "editor", "viewer"])
            self.assertEqual(design(goal, json.dumps(schema)), schema)

    def test_dependencies_and_external_requests(self):
        for goal, target, deps in (
            ("إدارة مكتبة", "loans", ["books", "members"]),
            ("حجوزات عيادة", "appointments", ["patients", "doctors"]),
            ("inventory management", "stock", ["products"]),
            ("Store orders", "orders", ["customers", "products"]),
            ("إدارة مهام", "tasks", ["projects"]),
        ):
            schema = design(goal)
            self.assertFalse(schema["reports"])
            index = {e["id"]: e["depends"] for e in schema["entities"]}
            self.assertEqual(index[target], deps)
            self.assertTrue(all(list(index).index(d) < list(index).index(target) for d in deps))
        self.assertEqual(len(design("clinic payments email hosting")["pending"]), 3)
        with self.assertRaises(ValueError):
            design("build a painting editor")

    def test_example_can_be_imported_in_reverse_order(self):
        raw = (ROOT / "examples/factory-domain.json").read_text()
        schema = design("Repairs", raw)
        payload = json.loads(raw)
        payload["entities"].reverse()
        before = deepcopy(payload)
        self.assertEqual(schema, design("Repairs", payload))
        self.assertEqual(payload, before)
        self.assertEqual(schema["entities"][1]["depends"], ["devices"])
        self.assertFalse(schema["entities"][1]["fields"][3]["required"])
        self.assertEqual(schema["reports"][0]["entity"], "repairs")
        self.assertTrue(schema["entities"][0]["fields"][0]["required"])

    def reject(self, entities, **options):
        with self.assertRaises(ValueError):
            design("Custom", {"title": "Custom", "entities": entities, **options})

    def test_rejects_invalid_references_and_metadata(self):
        def ref(name, label, target):
            return dict(id=name, title=label, fields=[dict(name="item", label="Item",
                                                          type="reference", ref=target)])
        self.reject([ref("rooms", "Rooms", "rooms")])
        self.reject([ref("rooms", "Rooms", "offices")])
        self.reject([ref("rooms", "Rooms", "offices"), ref("offices", "Offices", "rooms")])
        self.reject([dict(simple(), depends=["offices"])])
        self.reject([simple()], roles=["owner"])
        self.reject([simple()], command="test")
        self.reject([simple()], reports=[{"id": "report", "title": "Status", "entity": "missing"}])
        self.reject([simple()], reports=[{"id": "rooms", "title": "Status", "entity": "rooms"}])
        self.reject([simple()], pending=["a\n---"])
        self.reject([simple(), simple()])
        self.reject([dict(simple(), fields=simple()["fields"] * 2)])

    def test_rejects_unsafe_names_unknown_types_and_invalid_keys(self):
        first = simple()["fields"][0]
        for name in ("id", "sqlite_db", "__proto__", "constructor", "with space", "select",
                     "../../admin", "rooms;drop", "Upper", "x" * 33, "غرف", 42, None):
            with self.subTest(name=name):
                self.reject([dict(simple(), id=name)])
                self.reject([dict(simple(), fields=[dict(first, name=name)])])
        for change in ({"type": "code"}, {"type": "reference"}, {"label": "</script>"},
                       {"ref": "other"}, {"required": 1}, {"default": "sql"}):
            self.reject([dict(simple(), fields=[dict(first, **change)])])
        for keys in ([[]], [["name", "name"]], [["absent"]], ["day"], [[None]],
                     [["name", "day"], ["day", "name"]]):
            self.reject([dict(simple(), unique=keys)])
        self.reject([dict(simple(), fields=[dict(first, required=False)], unique=[["name"]])])

    def test_rejects_invalid_or_oversized_input(self):
        self.reject([])
        self.reject([dict(simple(), id=f"item{i}", title=f"Item {i}") for i in range(13)])
        for payload in ("[]", " " * 65537, '{"title": "a", "title":"b"}', "[" * 5000,
                        {"entities": []}, [], False):
            with self.assertRaises(ValueError):
                design("Custom", payload)
