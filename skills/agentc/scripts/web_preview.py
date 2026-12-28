"""Offline Chromium journeys on fixtures or reviewed, text-only static release pages."""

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
      javaScriptEnabled: process.argv[1] !== 'static',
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
    let journey, screenshot;
    if (process.argv[1] === 'static') {
      const {html, version} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
      await page.setContent(html);
      const heading = page.getByRole('heading', {level: 1});
      journey = await heading.count() === 1 && await heading.isVisible() &&
                await heading.innerText() === 'Release ' + version;
      // Replace every visible text node before taking the screenshot.
      await page.evaluate(() => {
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
          const node = walker.currentNode;
          node.data = node.data.replace(/\S/g, '█');
        }
      });
      screenshot = await page.screenshot({animations: 'disabled'});
    } else {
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
      journey = await page.getByRole('status').innerText() === 'Booked';
      const sensitive = page.locator('[data-private]');
      if (await sensitive.count() !== 1) throw Error('missing redaction target');
      screenshot = await page.screenshot({
        mask: [sensitive], maskColor: '#000000', animations: 'disabled'
      });
    }
    await context.close();
    process.stdout.write(JSON.stringify({
      journey, errors, image: screenshot.toString('base64')
    }));
  } finally {
    await browser.close();
  }
})().catch(() => { process.exitCode = 1; });
"""


def _chromium(case, payload=b""):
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
            ["node", "-e", _SCRIPT, case], cwd=root, env=env,
            input=payload, capture_output=True, timeout=25, check=True,
        )
        return json.loads(result.stdout)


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
            self._result = _chromium(self.case)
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


class StaticBrowser(SyntheticBrowser):
    """Add an offline Chromium smoke to a verified local Git mirror provider."""

    def __init__(self, provider, candidate, index_sha256, version):
        from quality_provider import LocalProvider
        if not isinstance(provider, LocalProvider) or type(version) is not int or version <= 0:
            raise ValueError("Expected local Git provider and numeric release version")
        self.provider = provider
        self.fixture_only = provider.fixture_only
        self.candidate = candidate
        self.index_sha256 = index_sha256
        self.version = version
        self.removed = self._active = False
        self._result = None

    def _capture(self, candidate):
        from hashlib import sha256
        from operations import _static_page
        if candidate != self.candidate or self.removed:
            raise ValueError("Wrong or expired candidate")
        if self._result is None:
            raw = self.provider._snapshot(candidate)["handover/index.html"]
            if len(raw) > 262144 or sha256(raw).hexdigest() != self.index_sha256:
                raise ValueError("Unapproved static page")
            page = raw.decode("utf-8")
            if not _static_page(page, self.version):
                raise ValueError("Only the reviewed text-only HTML subset is allowed")
            payload = json.dumps(dict(html=page, version=self.version)).encode()
            self._result = _chromium("static", payload)
        return self._result

    def check(self, candidate, name):
        if name == "browser":
            result = self._capture(candidate)
            return result["journey"] is True and result["errors"] == []
        # Preserve operator-defined user journey tests as a separate requirement.
        return self.provider.check(candidate, name)
