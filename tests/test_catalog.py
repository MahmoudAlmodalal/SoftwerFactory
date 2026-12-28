"""Exercise the public builder and its standalone HTML output."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "docs").mkdir()
        for name in ("build_catalog.py", "catalog.template.html", "docs/catalog.md"):
            shutil.copy(ROOT / name, self.root / name)
        self.catalog = yaml.safe_load((ROOT / "catalog.yaml").read_text())
        self.entries = self.catalog["entries"]

    def build(self, valid=True):
        (self.root / "catalog.yaml").write_text(yaml.safe_dump(self.catalog))
        result = subprocess.run(
            [sys.executable, "build_catalog.py"],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode == 0, valid, result.stderr)

    def test_published_outputs_reproduce_and_cover_every_section(self):
        self.assertEqual(len({e["category"] for e in self.entries}), 27)
        self.build()
        for name in ("catalog.html", "docs/catalog-report.md"):
            output = (self.root / name).read_text()
            self.assertEqual(output, (ROOT / name).read_text())
            for entry in self.entries:
                self.assertIn(entry["id"], output)
        self.assertIn(str(self.catalog["reviewed_on"]), output)

    def test_reject_missing_section_and_duplicate_id(self):
        first = self.entries[0]
        self.entries.append(first)
        self.build(valid=False)
        self.entries[:] = [
            e for e in self.entries if e["category"] != first["category"]
        ]
        self.build(valid=False)

    def test_evidence_and_unique_approval_per_target(self):
        entry = self.entries[0]
        entry.update(
            status="approved",
            license="MIT",
            risk="low",
            commit="a" * 40,
            target={"platform": "web", "version": "1", "environment": "Linux"},
        )
        self.build(valid=False)
        entry["evidence"] = "docs/result.md"
        self.build(valid=False)
        (self.root / entry["evidence"]).write_text("Test passed")
        other = dict(entry, id="backup", status="alternative", evidence=None)
        self.entries.append(other)
        self.build()
        report = (self.root / "docs/catalog-report.md").read_text()
        self.assertIn("result.md", report)
        self.assertIn("backup", report)
        other.update(status="approved", evidence=entry["evidence"])
        self.build(valid=False)
        other["target"] = dict(entry["target"], version="2")
        self.build()

    def test_offline_combined_filters_and_reset(self):
        browser = (
            os.getenv("AGENTC_CHROMIUM")
            or shutil.which("chromium")
            or shutil.which("google-chrome")
        )
        if not browser:
            self.skipTest("Set AGENTC_CHROMIUM for the offline browser test")
        self.build()
        page = self.root / "catalog.html"
        script = """
        <script>
        function choose(label, value) {
          const control=document.querySelector('[aria-label="'+label+'"]');
          control.value=value;
          control.dispatchEvent(new Event('input',{bubbles:true}));
        }
        const ids=()=>Array.from(document.querySelectorAll('article code'), e=>e.textContent);
        choose('المنصة','web');
        choose('الإصدار','5.2');
        const mismatch=ids();
        choose('الإصدار','19');
        const hits=ids(), label=document.querySelector('article').textContent;
        choose('بحث','Django');
        const unrelated=ids();
        choose('بحث','React');
        const matching=ids();
        choose('الدعم','execution');
        const verified=ids();
        document.querySelector('button').click();
        document.title=JSON.stringify([mismatch,hits,label.includes('تخطيط فقط'),unrelated,matching,verified,ids().length]);
        </script>"""
        page.write_text(page.read_text().replace("</html>", script + "</html>"))
        modules = os.getenv("NODE_PATH", str(Path.home() / ".cache/agentc-tools/node_modules"))
        if shutil.which("node") and any(
            (Path(d) / "playwright-core").is_dir() for d in modules.split(os.pathsep)
        ):
            # Exercise the actual offline HTML even on managed browsers which
            # prohibit file:// navigation. No local HTTP server is necessary.
            js = """
            const {chromium} = require('playwright-core');
            (async () => {
              const browser = await chromium.launch({executablePath: process.argv[1]});
              try {
                const page = await browser.newPage({offline: true});
                await page.setContent(require('node:fs').readFileSync(process.argv[2], 'utf8'));
                console.log(await page.title());
              } finally { await browser.close(); }
            })().catch(error => {console.error(error); process.exitCode = 1;});
            """
            title = subprocess.check_output(
                ["node", "-e", js, browser, page], text=True, timeout=30,
                env=dict(os.environ, NODE_PATH=modules),
            )
        else:
            html = subprocess.check_output(
                [browser, "--headless", "--disable-gpu", "--disable-background-networking",
                 f"--user-data-dir={self.root / 'profile'}", "--dump-dom", page.as_uri()],
                text=True, timeout=20,
            )
            title = html.split("<title>")[1].split("</title>")[0]
        react = ["react-best-practices"]
        self.assertEqual(
            json.loads(title), [[], react, True, [], react, [], len(self.entries)]
        )
