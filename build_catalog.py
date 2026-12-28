"""Build the offline catalog with Python 3 and PyYAML."""
import json
from collections import Counter
from pathlib import Path
import yaml

root = Path(__file__).resolve().parent
items = yaml.safe_load((root / "catalog.yaml").read_text())["entries"]
categories = {row.split("|")[1].strip() for row in (root / "docs/catalog.md").read_text().splitlines() if row.startswith("| ") and row[2].isascii() and row[2].isalpha()}
assert categories == {i["category"] for i in items}
assert len(items) == len({i["id"] for i in items})
assert all(i["status"] in {"discovered","candidate","verified","approved","alternative","rejected","missing"} for i in items)
assert all(not i["source"] or i["source"].startswith("https://github.com/") for i in items)
approved = [i for i in items if i["status"] == "approved"]
assert all(i["commit"] and i["license"] and i["risk"] for i in approved)
assert len({(i["responsibility"],json.dumps(i["compatibility"],sort_keys=True)) for i in approved}) == len(approved)
template = (root / "catalog.template.html").read_text()
(root / "catalog.html").write_text(template.replace("__DATA__",json.dumps(items,ensure_ascii=False).replace("<",r"\u003c")))
print(len(categories), "categories", Counter(i["status"] for i in items))
