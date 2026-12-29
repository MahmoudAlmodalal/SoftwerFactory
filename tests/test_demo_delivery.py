import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing, contextmanager
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


class LocalDeployments(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = str(sock.getsockname()[1])

    def cmd(self, operation, app, *args):
        return [ROOT / "agentc", "demo", operation, app, "--root", self.base, "--port", self.port, *args]

    def call(self, *args):
        return json.loads(subprocess.check_output(self.cmd(*args), timeout=8))

    @contextmanager
    def launch(self, app):
        pin = self.call("plan", app)["digest"]
        with subprocess.Popen(self.cmd("serve", app, "--digest", pin),
                              stdout=subprocess.PIPE, text=True) as process:
            try:
                info = json.loads(process.stdout.readline())
                self.assertEqual(self.call("health", app), info)
                yield info["url"]
            finally:
                process.terminate()
                process.wait(timeout=5)

    def test_serve_backup_restore_restart(self):
        for app in ("clinic", "exam"):
            with self.subTest(app=app):
                self.assertRaises(subprocess.CalledProcessError, self.call, "serve", app, "--digest", "0"*64)
                with self.launch(app) as url:
                    with urlopen(url, timeout=3) as response:
                        self.assertIn(b'lang="ar"', response.read())
                    snapshot = self.call("snapshot", app)
                    args = ["restore", app, "--snapshot", snapshot["snapshot"], "--digest"]
                    self.assertRaises(subprocess.CalledProcessError, self.call, *args, snapshot["digest"])
                db = self.base / app / "data.sqlite3"
                with closing(sqlite3.connect(db)) as conn:
                    conn.execute("CREATE TABLE after_backup(id INTEGER)")
                self.assertRaises(subprocess.CalledProcessError, self.call, *args, "0"*64)
                self.assertEqual(self.call(*args, snapshot["digest"])["state"], "restored")
                with closing(sqlite3.connect(db)) as conn:
                    self.assertFalse(conn.execute("SELECT name FROM sqlite_master WHERE name='after_backup'").fetchone())
                with self.launch(app):
                    pass

    def test_monitor_requires_consent_and_groups_repeated_outage(self):
        import sys
        sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
        from policy import Policy
        store = self.base / "operator"
        options = ["monitor", "clinic", "--store", store, "--actor", "owner", "--event"]
        with self.launch("clinic"):
            self.assertRaises(subprocess.CalledProcessError, self.call, *options, "denied")
            policy = Policy(store, self.base / "clinic")
            policy.configure("owner", "demo")
            policy.approve("owner", "monitor", "availability", "3600")
            self.assertIsNone(self.call(*options, "healthy")["incident"])
        first = self.call(*options, "outage")["incident"]
        self.assertIsNotNone(first)
        self.assertEqual(first, self.call(*options, "outage-again")["incident"])

    @unittest.skipUnless(os.getenv("AGENTC_BROWSER_TEST") == "1", "opt-in Chromium")
    def test_restored_exam_must_not_display_stale_receipt(self):
        with self.launch("exam") as url:
            env = dict(os.environ)
            env.setdefault("NODE_PATH", str(Path.home()/".cache/agentc-tools/node_modules"))
            subprocess.run(["node", "-e", """
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.AGENTC_CHROMIUM,chromiumSandbox:true});
 try {
   const page=await browser.newPage();
   page.setDefaultTimeout(5000);
   await page.goto(process.argv[1]);
   await page.evaluate(()=>localStorage.setItem("exam-1.attempt-1.receipt",
     JSON.stringify({text:"previous",status:"accepted"})));
   await page.reload();
   await page.getByText("لم يجد الخادم",{exact:false}).waitFor();
   assert(await page.locator("#send").isEnabled());
   assert.equal(await page.locator("#answer").inputValue(),"previous");
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
""", url], env=env, check=True, timeout=20)

    @unittest.skipUnless(os.getenv("AGENTC_BROWSER_TEST") == "1", "opt-in Chromium")
    def test_reschedule_mobile_and_desktop(self):
        with self.launch("clinic") as url:
            env = dict(os.environ)
            env.setdefault("NODE_PATH", str(Path.home()/".cache/agentc-tools/node_modules"))
            subprocess.run(["node", "-e", """
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.AGENTC_CHROMIUM,chromiumSandbox:true});
 try {
  for (const width of [375,1360]){
   const page=await browser.newPage({viewport:{width,height:820},isMobile:width<500,hasTouch:width<500});
   page.setDefaultTimeout(5000);
   await page.goto(process.argv[1]);
   await page.getByTestId("slot-09:00").click();
   await page.getByTestId("confirm").click();
   await page.locator(".move").click();
   await page.getByTestId("slot-10:00").click();
   await page.getByTestId("confirm").click();
   await page.locator("time",{hasText:"10:00"}).waitFor();
   await page.reload();
   await page.locator("time",{hasText:"10:00"}).waitFor();
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.locator(".cancel").click();
   await page.getByTestId("slot-10:00").waitFor();
   await page.close();
  }
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
""", url], env=env, check=True, timeout=35)
