"""Public CLI and offline gallery acceptance tests."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills/agentc/scripts/agentc.py"
CACHE = Path.home() / ".cache"
BROWSERS = sorted(
    (CACHE / "ms-playwright").glob("chromium_headless_shell-*/*/chrome-headless-shell")
)
BROWSER = (
    os.getenv("AGENTC_CHROMIUM")
    or shutil.which("chromium")
    or (BROWSERS and BROWSERS[-1])
)
NODE_PATH = os.getenv("NODE_PATH", str(CACHE / "agentc-tools/node_modules"))
HAS_RENDERER = bool(
    BROWSER
    and shutil.which("node")
    and any(
        (Path(folder) / "playwright-core").is_dir()
        for folder in NODE_PATH.split(os.pathsep)
    )
)


class Views(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.clinic = json.loads((ROOT / "examples/clinic.json").read_text())

    def cli(self, *args, answers=None):
        return subprocess.run(
            [
                sys.executable,
                str(CLI),
                "--project",
                str(self.project),
                "--input",
                "-",
                *args,
            ],
            input=json.dumps(answers or {}),
            check=False,
            capture_output=True,
            text=True,
        )

    def plan(self, *args, **kwargs):
        result = self.cli(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_save_supported_selection_and_explain_custom_request(self):
        self.plan("--save", "--diagrams", "context,mindmap,state", answers=self.clinic)
        views = self.plan()["diagrams"]
        self.assertEqual(views["selected"], ["context", "state"])
        self.assertEqual(set(views["questions"]), set(views["options"]))
        self.assertEqual(len(views["questions"]), 12)
        self.assertTrue(all(q.endswith("؟") for q in views["questions"].values()))
        self.assertIn("Unsupported", views["unsupported"]["mindmap"])
        self.assertNotEqual(self.cli("--generate").returncode, 0)

    def browse(self, plan, actions):
        self.assertIn("gallery", plan, plan.get("render_error"))
        script = self.project / "review.cjs"
        script.write_text(
            """
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({executablePath: process.argv[2]});
  try {
    const page = await browser.newPage({offline:true, viewport:{width:360,height:720}});
    page.setDefaultTimeout(4000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const file = require('node:url').fileURLToPath(process.argv[3]);
    // Provide a local origin so relative SVGs and hash navigation work offline.
    const path = require('node:path');
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== 'https://gallery.test') return route.abort();
      if (url.pathname === '/') return route.fulfill({path: file});
      if (!/^[/]diagrams[/][a-z-]+[.]svg$/.test(url.pathname)) return route.abort();
      return route.fulfill({path: path.join(path.dirname(file), url.pathname)});
    });
    await page.goto('https://gallery.test/');
    const download = async (selector, name) => {
      const file = page.waitForEvent('download');
      await page.click(selector);
      await (await file).saveAs(name);
    };
    """
            + actions
            + """
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
  } finally { await browser.close() }
})().catch(e => { console.error(e); process.exitCode=1 });
"""
        )
        result = subprocess.run(
            ["node", script, BROWSER, Path(plan["gallery"]).as_uri()],
            cwd=self.project,
            check=False,
            env=dict(os.environ, NODE_PATH=NODE_PATH),
            capture_output=True,
            text=True,
            timeout=45,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(
        HAS_RENDERER, "Requires Chromium and local Node rendering tools"
    )
    def test_installed_aliases_resume_and_export_after_restart(self):
        """Exercise both installed entry scripts without starting subscription hosts."""
        env = dict(os.environ, HOME=str(self.project), NODE_PATH=NODE_PATH,
                   AGENTC_CHROMIUM=str(BROWSER))
        for mode in ("new", "existing"):
            with self.subTest(mode=mode):
                project = self.project / mode
                project.mkdir()
                if mode == "existing":
                    (project / "package.json").write_text('{"dependencies":{"react":"18"}}')

                def invoke(script, *flags, answers=None):
                    return json.loads(subprocess.check_output(
                        [sys.executable, "-B", script, "--project", project, *flags],
                        input=json.dumps(answers).encode() if answers else None,
                        env=env, cwd=project, timeout=120,
                    ))

                setup = ROOT / "setup_agentc.py"
                invoke(setup, "--apply")
                entry = "skills/agentc/scripts/agentc.py"
                invoke(project / ".agents" / entry, "--input", "-", "--save",
                       answers=dict(self.clinic, mode=mode))
                plan = invoke(project / ".claude" / entry, "--request", "استكمل",
                              "--diagrams", "context", "--generate")
                self.assertEqual(plan["answers"]["mode"], mode)
                if mode == "existing":
                    self.assertIn("React", json.dumps(plan["observed"]))
                self.browse(plan, """
                    await page.click('#apply');
                    await page.fill('#note', 'Check appointment conflict');
                    await download('#export', 'feedback.json');
                """)
                feedback = self.project / "feedback.json"
                report = json.loads(feedback.read_text())
                manifest = Path(plan["revision"]) / "review-manifest.json"
                self.assertEqual(report["revision"], json.loads(manifest.read_text())["revision"])
                self.assertIn("Check appointment conflict", feedback.read_text())
                feedback.unlink()
                self.assertTrue(invoke(setup, "doctor")["matches_source"])
                invoke(setup, "uninstall", "--apply")
                self.assertTrue(manifest.exists())

    @unittest.skipUnless(
        HAS_RENDERER, "Requires Chromium and local Node rendering tools"
    )
    def test_narrow_offline_gallery_exports_only_checked_views(self):
        plan = self.plan(
            "--generate",
            "--diagrams",
            "context,state,journey",
            answers=dict(
                self.clinic, name="AppointmentSchedulingAdministrationService"
            ),
        )
        self.browse(
            plan,
            """
    await page.uncheck('input[value=journey]');
    await page.click('#apply');
    for (const id of ['state', 'context']) {
      await page.selectOption('#pick', id);
      await page.waitForFunction(id => {
        const image = document.querySelector('#diagram');
        return image.src.endsWith('/'+id+'.svg') && image.complete && image.naturalWidth;
      }, id);
    }
    await download('#zip', 'views.zip');
""",
        )
        with ZipFile(self.project / "views.zip") as archive:
            self.assertCountEqual(
                archive.namelist(),
                ["context.mmd", "context.svg", "state.mmd", "state.svg"],
            )
            for name in archive.namelist():
                self.assertEqual(
                    archive.read(name),
                    (Path(plan["revision"]) / "diagrams" / name).read_bytes(),
                )

    @unittest.skipUnless(
        HAS_RENDERER, "Requires Chromium and local Node rendering tools"
    )
    def test_compare_cancellation_after_import_and_reject_stale_notes(self):
        first = self.plan(
            "--generate",
            "--diagrams",
            "state,context",
            answers=dict(self.clinic, transitions=[["Booked", "cancel", "Cancelled"]]),
        )
        self.browse(
            first,
            """
    await page.click('#apply');
    await page.selectOption('#decision', {index:2});
    await page.fill('#note', 'Request cancellation before refund');
    await download('#export', 'notes.json');
""",
        )
        notes = self.project / "notes.json"
        second = self.plan(
            "--feedback",
            str(notes),
            answers={"transitions": [["Booked", "request cancellation", "Pending"]]},
        )
        imported = json.loads(
            (Path(second["revision"]) / "previous-feedback.json").read_text()
        )
        self.assertEqual(imported[0]["note"], "Request cancellation before refund")
        self.browse(
            second,
            """
    await page.click('#apply');
    await page.waitForFunction(() => {
      const images = [...document.querySelectorAll('main img')].filter(i=>i.offsetWidth);
      return images.length === 2 && images.every(i=>i.complete && i.naturalWidth) &&
        images[0].src !== images[1].src;
    });
    const diff = await page.innerText('pre');
    assert.match(diff, /^- .*: cancel$/m);
    assert.match(diff, /^\\+ .*: request cancellation$/m);
    await page.selectOption('#pick', 'context');
    await page.waitForSelector('pre', {state:'hidden'});
""",
        )
        stale = self.cli("--feedback", str(notes))
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("revision", stale.stderr)

    def test_api_contract_change_reopens_context_only(self):
        api = self.project / "openapi.yaml"
        api.write_text("openapi: 3.0.0")
        args = ("--generate", "--diagrams", "context,state")
        first = self.plan(*args, answers=dict(self.clinic, mode="existing"))["design_contracts"]
        self.assertEqual(first["context"]["observed"][0]["source"], "openapi.yaml")
        api.write_text("openapi: 3.1.0")
        second = self.plan()["design_contracts"]
        self.assertNotEqual(first["context"]["revision"], second["context"]["revision"])
        self.assertEqual(first["state"], second["state"])
