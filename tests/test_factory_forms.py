import json
from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import factory_forms
import factory_mcp


def example():
    return {
        "title": "إعارة الكتب",
        "fields": [["الرسوم", "number"], ["الكتاب", "text"], ["الموعد", "datetime-local"],
                   ["الهاتف", "tel"]],
        "unique": [2, 1],
        "sum": 0,
    }


class Forms(unittest.TestCase):
    def reject(self, *forms):
        with self.assertRaises(ValueError):
            factory_forms.recipes({"forms": list(forms)})

    def test_valid_schema_is_stable_and_detached(self):
        form = example()
        payload = {"forms": [form]}
        catalog = factory_forms.recipes(json.dumps(payload))
        key, recipe = next(iter(catalog.items()))
        self.assertRegex(key, r"^custom-[a-f0-9]{16}$")
        self.assertEqual(recipe["sum"], 0)
        self.assertEqual(recipe["unique"], [1, 2])
        self.assertIn("الرسوم", recipe["acceptance"])
        self.assertEqual(recipe["match"], ".+")
        self.assertEqual(len(factory_mcp.compile_fields(recipe["fields"])), 4)
        form["unique"].reverse()
        self.assertEqual(factory_forms.recipes(payload), catalog)
        form["fields"][0][0] = "الغرامة"
        self.assertEqual(recipe["fields"][0][0], "الرسوم")
        self.assertNotIn(key, factory_forms.recipes(payload))

    def test_optional_keys_and_canonical_names(self):
        form = {"title": "Cafe\u0301", "fields": [["Table 1", "text"]]}
        catalog = factory_forms.recipes({"forms": [example(), form]})
        self.assertEqual(set(catalog), set(factory_forms.recipes({"forms": [form, example()]})))
        recipe = list(catalog.values())[1]
        self.assertEqual(set(recipe), {"title", "fields", "match", "acceptance"})
        self.assertEqual(recipe["title"], "Café")
        self.assertEqual(yaml.safe_load("description: " + recipe["title"])["description"], "Café")
        self.reject(form, dict(form, title="CAFÉ"))
        self.reject(dict(form, fields=[["column", "text"], ["Column", "number"]]))

    def test_rejects_control_and_markup_in_labels(self):
        for name in ("../x", "C:\\tmp", "a\nb", "a\r---", "a\u2028b", "a\u0085b", "a\u202eb",
                     "a\0b", "a: yes", "false", "ON", "null", "a # comment", "a **b**",
                     "[x](url)", "a<script>", "{{secret}}", "x;alert(1)", "x\u200by", "َ", 0, None):
            with self.subTest(name=name):
                self.reject(dict(example(), title=name))
                self.reject({"title": "Records", "fields": [[name, "text"]]})

    def test_indices_must_be_distinct_integers_pointing_at_matching_columns(self):
        for invalid in (None, 1.5, "0", {}, True, False, -1, 4, []):
            with self.subTest(invalid=invalid):
                self.reject(dict(example(), sum=invalid))
                self.reject(dict(example(), unique=[invalid]))
        self.reject(dict(example(), unique=[]))
        self.reject(dict(example(), unique=[1, 1]))
        self.reject(dict(example(), sum=1))

    def test_rejects_untrusted_properties_and_malformed_or_oversized_payloads(self):
        for field in ("acceptance", "match", "id", "paths", "host", "operation", "script"):
            self.reject({**example(), field: "x"})
        for invalid in (None, [], {}, {"forms": [example()], "other": 1}, '{"forms":[],"forms":[]}',
                        '{"forms":[{"title":"A","title":"B","fields":[["X","text"]]}]}',
                        "[" * 2000 + "]" * 2000, " " * 65537):
            with self.assertRaises(ValueError):
                factory_forms.recipes(invalid)
        self.reject(*[dict(example(), title="Name " + str(i)) for i in range(9)])
        self.reject(dict(example(), title="A" * 73))
        for fields in ([["Column", "password"]], [["a", "text", None]], ["ab"], None,
                       [["A" * 49, "text"]], [["F" + str(i), "text"] for i in range(13)]):
            self.reject({"title": "Records", "fields": fields})
