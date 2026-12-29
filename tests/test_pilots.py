"""Local synthetic acceptance. Chromium mobile emulation exercises the web client only."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from examples.pilots import bookings, exam, legacy

ROOT = Path(__file__).resolve().parents[1]
BROWSER = """
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({executablePath:process.env.AGENTC_CHROMIUM,
                                         chromiumSandbox:true});
  try {
    const mobile = process.argv[2] === "mobile";
    const context = await browser.newContext({isMobile:mobile, hasTouch:mobile,
      viewport:{width:mobile ? 390 : 1200, height:820}});
    const page = await context.newPage();
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on("pageerror", err => errors.push(err.message));
    await page.goto(process.argv[1]);
    await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
    await page.reload();
    assert(await page.evaluate(() => !!navigator.serviceWorker.controller));
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    await context.setOffline(true);
    const field = page.getByRole("textbox");
    await field.fill("تمتص الماء");
    await page.reload();
    assert.equal(await field.inputValue(), "تمتص الماء");
    await page.getByRole("button").click();
    await page.getByText("بانتظار الاتصال لإعادة التسليم").waitFor();
    await page.evaluate(() => localStorage.setItem("exam-1.attempt-1", "other tab"));
    await page.reload();
    await page.getByText("بانتظار الاتصال لإعادة التسليم").waitFor();
    assert.equal(await field.inputValue(), "تمتص الماء");
    console.log("offline");
    await new Promise(resolve => process.stdin.once("data", resolve));
    await context.setOffline(false);
    await page.getByText("وصلت بعد الموعد وأُحيلت للمراجعة").waitFor();
    await page.reload();
    assert(await page.getByRole("button").isDisabled());
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
"""


class Pilots(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)

    def test_exam_clock_and_retry(self):
        path = self.root / "exam.db"
        service = exam.Exam(path, 100, lambda: 99)
        self.assertEqual(service.submit("A")["status"], "accepted")
        restarted = exam.Exam(path, 999, lambda: 120)
        self.assertEqual(restarted.submit("A"), {"status": "accepted", "receipt": 1})
        with self.assertRaises(ValueError):
            restarted.submit("B")
        at_close = exam.Exam(self.root / "late.db", 100, lambda: 100)
        with ThreadPoolExecutor(2) as pool:
            receipts = list(pool.map(at_close.submit, ["C", "C"]))
        self.assertEqual(receipts, [{"receipt": 1, "status": "late-review"}] * 2)

    @unittest.skipUnless(os.getenv("AGENTC_BROWSER_TEST") == "1", "opt-in Chromium")
    def test_offline_exam(self):
        import selectors
        for platform in ("desktop", "mobile"):
            with self.subTest(platform=platform):
                now = [50]
                service = exam.Exam(self.root / platform, 100, lambda: now[0])
                with exam.serve(service) as server:
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    env = dict(os.environ)
                    env.setdefault("NODE_PATH", str(Path.home() / ".cache/agentc-tools/node_modules"))
                    if chromium := shutil.which("chromium"):
                        env.setdefault("AGENTC_CHROMIUM", chromium)
                    try:
                        with subprocess.Popen(["node", "-e", BROWSER, server.origin, platform],
                                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                              env=env, text=True) as child:
                            try:
                                with selectors.DefaultSelector() as poll:
                                    poll.register(child.stdout, selectors.EVENT_READ)
                                    self.assertTrue(poll.select(timeout=25))
                                    self.assertEqual(child.stdout.readline().strip(), "offline")
                                now[0] = 101
                                child.communicate("reconnect\n", timeout=20)
                                self.assertEqual(child.returncode, 0)
                            finally:
                                if child.poll() is None:
                                    child.kill()
                    finally:
                        server.shutdown()
                        thread.join()
                with closing(sqlite3.connect(service.path)) as db:
                    self.assertEqual(db.execute("SELECT * FROM submission").fetchall(),
                                     [(1, "تمتص الماء", "late-review")])
                self.assertEqual(service.submit("تمتص الماء")["status"], "late-review")
                with closing(sqlite3.connect(service.path)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM submission").fetchone(), (1,))

    def test_adoption_migration_concurrency_and_rollback(self):
        project = self.root / "existing"
        project.mkdir()
        shutil.copy(legacy.__file__, project / "legacy.py")
        (project / "requirements.txt").write_text("# Python standard library only\n")
        path = project / "booking.db"
        legacy.seed(path)
        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "user.name=Fixture", "-c", "user.email=pilot@example.org",
                 "-c", "core.hooksPath=/dev/null", *args], cwd=project)
        git("init", "-qb", "main")
        git("add", ".")
        git("commit", "-qm", "Synthetic existing booking system")
        preview = json.loads(subprocess.check_output([
            sys.executable, "-B", ROOT / "skills/agentc/scripts/agentc.py",
            "--project", project, "--input", "-"],
            input=json.dumps({"mode": "existing", "name": "حجوزات", "preserve": "الحجوزات"}).encode()))
        self.assertIn("observed", preview)
        self.assertEqual(git("status", "--porcelain"), b"")
        backup = self.root / "before.db"
        with closing(sqlite3.connect(path)) as db, closing(sqlite3.connect(backup)) as target:
            db.backup(target)
        git("switch", "-qc", "feat/reminders")
        shutil.copy(bookings.__file__, project / "bookings.py")
        bookings.migrate(path)
        bookings.migrate(path)
        self.assertFalse(bookings.book(path, "09:00", "guest-3"))
        for slot in ("9:00", "09:00 ", "24:00", "09:60"):
            with self.assertRaises(ValueError):
                bookings.book(path, slot, "guest-3")
        git("add", "bookings.py")
        git("commit", "-qm", "Add reminders with unique canonical slots")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda name: bookings.book(path, "10:00", name),
                                    ["guest-2", "guest-3"]))
        self.assertCountEqual(results, [False, True])
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT minutes FROM reminder").fetchall(), [(30,)])
        # Keep runtime data out of a code rollback.
        git("revert", "--no-edit", "HEAD")
        self.assertFalse((project / "bookings.py").exists())
        self.assertEqual(legacy.bookings(path)[0], ("09:00", "guest-1"))
        self.assertEqual(len(legacy.bookings(path)), 2)
        restored = self.root / "restored.db"
        with closing(sqlite3.connect(backup)) as source, closing(sqlite3.connect(restored)) as target:
            source.backup(target)
        self.assertEqual(legacy.bookings(restored), [("09:00", "guest-1")])
        self.assertEqual(len(legacy.bookings(path)), 2)

    def test_conflicting_legacy_rows_require_resolution(self):
        path = self.root / "old.db"
        legacy.seed(path)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("INSERT INTO booking VALUES (2,'09:00','guest-2')")
        rows = legacy.bookings(path)
        with self.assertRaises(sqlite3.IntegrityError):
            bookings.migrate(path)
        self.assertEqual(legacy.bookings(path), rows)
