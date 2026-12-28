"""Offline Chromium journeys on built-in synthetic pages. No URLs or user HTML."""

import base64
import json
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path


_SCRIPT = r"""
const {chromium} = require('playwright-core');
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.AGENTC_CHROMIUM,
    chromiumSandbox: true, timeout: 10000
  });
  try {
    const context = await browser.newContext({
      offline: true, serviceWorkers: 'block', viewport: {width: 640, height: 320}
    });
    await context.route('**/*', route => route.abort());
    const page = await context.newPage();
    page.setDefaultTimeout(3000);
    const errors = [];
    page.on('pageerror', () => errors.push('pageerror'));
    page.on('console', message => {
      if (message.type() === 'error') errors.push('console-error');
    });
    await page.setContent(`
      <!doctype html><html lang="en"><head>
      <meta http-equiv="Content-Security-Policy"
            content="default-src 'none'; script-src 'unsafe-inline'">
      <title>Reservation fixture</title></head>
      <body><h1>Book a room</h1>
      <p>Guest <span data-private>TEST-GUEST-42</span></p>
      <button type="button">Reserve</button><p role="status">Pending</p>
      <script>
        document.querySelector('button').onclick = () => {
          ${process.argv[1] === 'broken'
            ? "console.error('TEST-GUEST-42'); throw Error('TEST-GUEST-42');"
            : "document.querySelector('[role=status]').textContent = 'Booked';"}
        };
      </script></body></html>`);
    await page.getByRole('button', {name: 'Reserve'}).click();
    const journey = await page.getByRole('status').innerText() === 'Booked';
    const sensitive = page.locator('[data-private]');
    if (await sensitive.count() !== 1) throw Error('missing redaction target');
    const screenshot = await page.screenshot({
      mask: [sensitive], maskColor: '#000000', animations: 'disabled'
    });
    await context.close();
    process.stdout.write(JSON.stringify({
      journey, errors, image: screenshot.toString('base64')
    }));
  } finally {
    await browser.close();
  }
})().catch(() => { process.exitCode = 1; });
"""


class SyntheticBrowser:
    """Add the browser, journey, page_errors and preview API to a fixture provider."""

    fixture_only = True
    isolated = True

    def __init__(self, provider, case):
        if case not in ("working", "broken"):
            raise ValueError("Use a built-in synthetic case")
        self.provider = provider
        self.case = case
        self.candidate = "synthetic-" + case
        self.removed = False
        self._result = None
        self._active = False

    def __getattr__(self, name):
        return getattr(self.provider, name)

    def _capture(self, candidate):
        if candidate != self.candidate or self.removed:
            raise ValueError("Wrong or expired fixture")
        if self._result is None:
            browser = os.environ.get("AGENTC_CHROMIUM") or shutil.which("chromium")
            if not browser:
                raise RuntimeError("Chromium required")
            with tempfile.TemporaryDirectory() as root:
                home = Path.home()
                modules = home / ".cache" / "agentc-tools" / "node_modules"
                env = dict(PATH=os.environ["PATH"], HOME=root, TMPDIR=root,
                           NODE_PATH=os.environ.get("NODE_PATH", str(modules)),
                           AGENTC_CHROMIUM=browser)
                result = subprocess.run(
                    ["node", "-e", _SCRIPT, self.case], cwd=root, env=env,
                    capture_output=True, timeout=25, check=True,
                )
                self._result = json.loads(result.stdout)
        return self._result

    def check(self, candidate, name):
        if name == "journey":
            return self._capture(candidate)["journey"] is True
        if name == "browser":
            return not self.page_errors(candidate)
        return self.provider.check(candidate, name)

    def page_errors(self, candidate):
        return list(self._capture(candidate)["errors"])

    @contextmanager
    def preview(self, candidate):
        if self._active:
            raise RuntimeError("Already reviewing")
        try:
            self._capture(candidate)
            self._active = True
            yield self
        finally:
            self._active = False
            self._result = None
            self.removed = True

    def redacted_screenshot(self):
        if not self._active:
            raise RuntimeError("Open a preview first")
        return base64.b64decode(self._result["image"], validate=True)
