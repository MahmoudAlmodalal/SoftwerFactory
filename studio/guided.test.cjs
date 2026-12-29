// Default Arabic journey, disposable working tree, no real hosts or grants.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { chromium } = require("playwright-core");
async function test() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "guided-test-"));
  const root = path.join(home, "example");
  fs.mkdirSync(path.join(root, "src"), { recursive: true });
  fs.writeFileSync(path.join(root, "src", "app.ts"), "");
  fs.writeFileSync(path.join(root, ".env"), "");
  fs.writeFileSync(path.join(home, "codex"), "#!/bin/sh\nexit 1\n", {
    mode: 0o700,
  });
  const old = { nodes: [{ kind: "approval", id: "accept" }], edges: [] };
  fs.mkdirSync(path.join(root, ".agentc", "discovery"), { recursive: true });
  const file = path.join(root, ".agentc", "discovery", "answers.json");
  fs.writeFileSync(file, JSON.stringify({ studio: { workflow: old } }));
  const server = spawn("./agentc", ["studio", "--project", root], {
    env: { HOME: home, PATH: home + ":/usr/bin:/bin" },
  });
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (b) => resolve(String(b).trim()));
      server.once("exit", () => reject(Error("Studio startup failed")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const page = await browser.newPage({
      viewport: { width: 1360, height: 900 },
    });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.setDefaultTimeout(8000);
    const button = (name) => page.getByRole("button", { name, exact: true });
    const click = (name) => button(name).click();
    const field = (name) => page.getByLabel(name, { exact: true });
    const fits = async () =>
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    await page.goto(url);
    await click("تشغيل مباشر");
    await field("المهمة").waitFor();
    await button("لوحة المهام").waitFor();
    await button("الإعدادات").waitFor();
    await fits();
    if (process.env.STUDIO_SCREENSHOTS)
      await page.screenshot({ path: "/tmp/agentc-home.png" });
    await page.setViewportSize({ width: 375, height: 812 });
    await fits();
    await field("المهمة").fill("حسّن رسالة الخطأ");
    await click("اختيار الملفات");
    await click("src");
    await page.getByRole("checkbox", { name: "src/app.ts" }).check();
    assert.equal(await page.getByText(".env").count(), 0);
    await click("حفظ كمسودة");
    await page.getByText("المسودة محفوظة", { exact: true }).waitFor();
    await click("فحص الجاهزية");
    await page.locator("#checks").waitFor();
    assert.equal(await button("طلب التشغيل").count(), 0);
    await fits();
    await page.reload();
    await page.locator("#checks").waitFor();
    assert.equal(await field("المهمة").inputValue(), "حسّن رسالة الخطأ");
    assert.deepEqual(JSON.parse(fs.readFileSync(file)).studio.workflow, old);
    await fits();
    await click("EN");
    await button("Recheck").waitFor();
    await fits();
    await click("Menu");
    await click("Advanced mode");
    await page.getByRole("heading", { name: "Overview" }).waitFor();
    await click("Menu");
    await click("Guided mode");
    assert.equal(await field("Task").inputValue(), "حسّن رسالة الخطأ");
    assert.deepEqual(errors, []);
    console.log(
      "Arabic guided draft, readiness recovery, workflow preservation and mobile layout passed",
    );
  } finally {
    server.kill();
    await browser?.close();
    fs.rmSync(home, { recursive: true, force: true });
  }
}
test().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
