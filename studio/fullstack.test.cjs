// Exercise the authenticated Studio API and the actual database project ZIP.
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright-core");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "studio-records-"));
  const project = path.join(home, "project");
  fs.mkdirSync(project);
  const server = spawn("./agentc", ["studio", "--project", project], {
    env: { HOME: home, PATH: process.env.PATH },
  });
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (chunk) => resolve(String(chunk).trim()));
      server.once("exit", () => reject(Error("Studio exited before startup")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const page = await browser.newPage({
      viewport: { width: 375, height: 812 },
    });
    page.setDefaultTimeout(10000);
    const errors = [];
    const actions = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (req) => {
      if (
        req.url().endsWith("/api") &&
        req.postDataJSON()?.action?.startsWith("factory.records.")
      ) {
        actions.push(req.postDataJSON());
      }
    });
    const click = (name) =>
      page.getByRole("button", { name, exact: true }).click();
    const fits = async () =>
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    await page.goto(url);
    const goal = "نظام مدرسة فيه طلاب ومدرسين وحضور وامتحانات وتقارير وصلاحيات";
    const request = page.getByLabel("طلب جديد", { exact: true });
    await request.fill(goal);
    await click("خطّط لتطبيق بقاعدة بيانات");
    await page
      .locator(".factory-tables summary")
      .filter({ hasText: "الحضور" })
      .click();
    await page
      .locator(".factory-tables details[open]")
      .getByText(/مرتبط بـ الطلاب/)
      .waitFor();
    assert.equal(await page.locator(".factory-tables details").count(), 5);
    assert.deepEqual(
      actions.map((r) => r.action),
      ["factory.records.plan"],
    );
    await fits();
    await click("ابنِ تطبيق قاعدة البيانات");
    await page.getByText("python3 -I server.py", { exact: true }).waitFor();
    assert.equal(actions.length, 2);
    assert.equal(actions[1].goal, goal);
    assert.ok(actions[1].id);
    const download = page.waitForEvent("download");
    await click("تنزيل تطبيق قاعدة البيانات · ZIP");
    const zip = await (await download).path();
    const digest = createHash("sha256")
      .update(fs.readFileSync(zip))
      .digest("hex");
    await page.getByText("بصمة حزمة التنزيل").click();
    await page.getByText("SHA-256 · " + digest, { exact: true }).waitFor();
    await fits();
    execFileSync("python3", [
      "-I",
      "-c",
      `
import json,sys,zipfile
with zipfile.ZipFile(sys.argv[1]) as bundle:
    assert bundle.testzip() is None
    assert {"server.py", "index.html", "schema.json", "schema.sql"} <= set(bundle.namelist())
    schema=json.loads(bundle.read("schema.json"))
    assert "attendance" in [row["id"] for row in schema["entities"]]
`,
      zip,
    ]);
    await click("رجوع");
    await click("EN");
    await page
      .getByLabel("New request", { exact: true })
      .fill("Library loans with reports");
    await click("Plan a database app");
    await page
      .getByRole("button", { name: "Build database app", exact: true })
      .waitFor();
    await fits();
    await page.getByLabel("New request", { exact: true }).fill("Inventory");
    assert.equal(
      await page
        .getByRole("button", { name: "Build database app", exact: true })
        .count(),
      0,
    );
    assert.equal(
      actions.filter((r) => r.action === "factory.records.build").length,
      1,
    );
    assert.deepEqual(errors, []);
  } finally {
    await browser?.close();
    server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
