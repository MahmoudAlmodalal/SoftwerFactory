// End-to-end exercise of a real local run, including revocable grants. No network services.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const cp = require("node:child_process");
async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "studio-smoke-"));
  const project = path.join(home, "agentc");
  fs.mkdirSync(project);
  fs.copyFileSync("README.md", path.join(project, "README.md"));
  const server = cp.spawn("./agentc", ["studio", "--project", project], {
    env: { ...process.env, HOME: home },
  });
  server.stderr.pipe(process.stderr);
  let browser, page;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (b) => resolve(b.toString().trim()));
      server.once("exit", () => reject(Error("Server closed")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    page = await browser.newPage({ viewport: { width: 1420, height: 960 } });
    page.setDefaultTimeout(7500);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const click = (name) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.addInitScript(() => localStorage.setItem("studio-mode", "advanced"));
    await page.goto(url);
    await click("EN");
    await click("Monitor");
    await click("Add sample to draft");
    await click("Save changes");
    await click("Confirm and start");
    for (const operation of ["run", "code"]) {
      await click("Review permissions");
      const granted = page.waitForResponse(
        (r) => r.request().postDataJSON()?.action === "permission.approve",
      );
      await click("Approve");
      assert.equal((await granted).status(), 200);
      await click("Monitor");
      await click("Resume");
    }
    await click("Approve Accept result");
    await page.getByText("Succeeded", { exact: true }).first().waitFor();
    await page.reload();
    await click("Monitor");
    await click("Inspect Calculate total");
    await page
      .getByText(/"total": 5/)
      .first()
      .waitFor();
    assert.deepEqual(errors, []);
    console.log("Local run, approval, result and reload passed");
  } catch (error) {
    if (page)
      console.error((await page.locator("article").innerText()).slice(0, 850));
    throw error;
  } finally {
    server.kill();
    if (browser) await browser.close();
    fs.rmSync(home, { recursive: true });
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
