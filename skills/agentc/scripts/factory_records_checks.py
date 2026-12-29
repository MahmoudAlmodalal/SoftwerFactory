"""Portable verification for the generated app. Uses only a disposable database."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("records", BASE / "server.py")
records = importlib.util.module_from_spec(spec)
spec.loader.exec_module(records)
schema = json.loads((BASE / "schema.json").read_text())


class Records(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.sqlite3"
        self.store = records.Store(schema, self.db)

    def test_schema(self):
        self.assertEqual(records.ddl(schema), (BASE / "schema.sql").read_text())
        for entity in schema["entities"]:
            file = BASE / ("table-" + entity["id"] + ".sql")
            self.assertEqual(records.ddl({"entities": [entity]}), file.read_text())

    def test_roles(self):
        path = "/api/records/" + schema["entities"][0]["id"]
        for method in ("POST", "DELETE", "PUT"):
            self.assertEqual(self.store.request(None, method, path, {})[0], 401)
            self.assertEqual(self.store.request("viewer", method, path, {})[0], 403)
        self.assertEqual(self.store.request("editor", "DELETE", path + "/1", {})[0], 403)

    def test_round_trip(self):
        ids = {}
        for entity in schema["entities"]:
            key = entity["id"]
            with self.subTest(entity=key):
                path = "/api/records/" + key
                values = {}
                for field in entity["fields"]:
                    if field["type"] == "reference":
                        value = ids[field["ref"]]
                    else:
                        value = {"text": "مثال", "date": "2030-02-01", "number": 10}[field["type"]]
                    values[field["name"]] = value
                code, result = self.store.request("editor", "POST", path, values)
                self.assertEqual(code, 201)
                ids[key] = result["id"]
                record = path + "/" + str(ids[key])
                self.assertEqual(self.store.request("editor", "PUT", record, values)[0], 200)
                self.store = records.Store(schema, self.db)
                self.assertEqual(self.store.request("viewer", "GET", path, {})[1]["rows"],
                                 [dict(values, id=ids[key])])
                if entity["unique"]:
                    with self.assertRaises(sqlite3.IntegrityError):
                        self.store.request("admin", "POST", path, values)
                for field in entity["fields"]:
                    if field["type"] == "reference":
                        invalid = dict(values, **{field["name"]: 999999})
                        with self.assertRaises(sqlite3.IntegrityError):
                            self.store.request("editor", "PUT", record, invalid)
                    if field["required"]:
                        with self.assertRaises(ValueError):
                            self.store.request("admin", "POST", path, dict(values, **{field["name"]: None}))
        reports = self.store.request("viewer", "GET", "/api/reports", {})[1]["reports"]
        self.assertEqual(len(reports), len(schema["reports"]))
        self.assertTrue(all(row["count"] == 1 for row in reports))
        for report in reports:
            for metric in report["metrics"]:
                self.assertEqual((metric["count"], metric["average"], metric["total"]), (1, 10, 10))
        for key in reversed(ids):
            path = "/api/records/" + key + "/" + str(ids[key])
            self.assertEqual(self.store.request("admin", "DELETE", path, {})[0], 200)


if __name__ == "__main__":
    unittest.main()
