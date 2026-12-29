const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { spawn } = require("node:child_process");
const { chromium } = require("playwright-core");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-factory-"));
  const project = path.join(home, "project");
  fs.mkdirSync(project);
  const server = spawn("./agentc", ["studio", "--project", project], {
    env: { HOME: home, PATH: process.env.PATH },
  });
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (d) => resolve(String(d).trim()));
      server.once("exit", () => reject(Error("Studio stopped")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const page = await browser.newPage({
      viewport: { width: 390, height: 840 },
    });
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const click = (name) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.goto(url);
    await page
      .getByLabel("طلب جديد", { exact: true })
      .fill("متجر مع سلة ودفع ولوحة إدارة");
    await click("خطّط لبناء تطبيق");
    await click("ابدأ البناء والاختبار");
    await page.getByText(/نجحت اختبارات المنطق/).waitFor();
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    const count = page.getByRole("progressbar");
    assert.equal(await count.getAttribute("value"), "12");
    await page.reload();
    await page.getByText("اكتمل البناء والاختبار").waitFor();
    await click("إعادة التحقق وتجهيز التنزيل");
    await page.getByText(/نجحت اختبارات المنطق/).waitFor();
    const file = path.join(home, "index.html");
    const download = page.waitForEvent("download");
    await click("ملف التطبيق");
    await (await download).saveAs(file);
    await page.route("https://app.test/", (route) =>
      route.fulfill({ path: file, contentType: "text/html" }),
    );
    await page.goto("https://app.test/");
    await page.getByLabel("المنتج").fill("قهوة");
    await page.getByLabel("السعر").fill("3.5");
    await click("إضافة");
    await click("أضف للسلة");
    await page.reload();
    await page.getByText("المجموع · 3.50").waitFor();
    await click("تأكيد تجريبي بدون دفع");
    await page.getByText("طلب تجريبي • 3.50").waitFor();
    assert.ok(
      await page
        .getByRole("button", { name: "تأكيد تجريبي بدون دفع" })
        .isDisabled(),
    );
    const editor = await browser.newPage();
    editor.setDefaultTimeout(8000);
    editor.on("pageerror", (e) => errors.push(e.message));
    await editor.goto(url);
    const goal = "نظام حجوزات عيادة";
    await editor.getByLabel("طلب جديد", { exact: true }).fill(goal);
    const editClick = (name) =>
      editor.getByRole("button", { name, exact: true }).click();
    await editClick("خطّط لبناء تطبيق");
    await editor.getByLabel("وضع التكلفة").selectOption("economy");
    const requested = editor.waitForRequest(
      (r) =>
        r.url().endsWith("/api") &&
        r.postDataJSON().action === "factory.agents",
    );
    await editClick("تجهيز خطة للوكلاء");
    assert.equal((await requested).postDataJSON().mode, "economy");
    await editor.getByText("متطلبات المشروع وترتيب التنفيذ").click();
    const brief = editor.waitForEvent("download");
    await editClick("تنزيل المتطلبات والمعمارية");
    const json = JSON.parse(
      fs.readFileSync(await (await brief).path(), "utf-8"),
    );
    assert.equal(json.prd.goal, goal);
    assert.ok(json.architecture.components.length > 1);
    await editClick("تحرير الخطة في الاستوديو");
    assert.equal(
      await editor.getByLabel("اسم المشروع", { exact: true }).inputValue(),
      goal,
    );
    const recovery = await browser.newPage({
      viewport: { width: 375, height: 812 },
    });
    recovery.setDefaultTimeout(8000);
    recovery.on("pageerror", (e) => errors.push(e.message));
    await recovery.goto(url);
    const recoverClick = (name) =>
      recovery.getByRole("button", { name, exact: true }).click();
    await recoverClick("EN");
    await recovery.getByLabel("New request", { exact: true }).fill("tasks");
    let checks = 0;
    await recovery.route("**/api", (route) => {
      if (route.request().postDataJSON().action !== "factory.status")
        return route.continue();
      ++checks;
      return route.fulfill({
        json: {
          status: checks === 1 ? "running" : "failed",
          events: [
            { task: "tasks-spec", status: "installed" },
            { task: "tasks-build", status: "retry" },
          ],
        },
      });
    });
    await recoverClick("Plan an app");
    await recovery.getByRole("button", { name: "Resume build" }).waitFor();
    assert.equal(
      await recovery.getByRole("progressbar").getAttribute("value"),
      "1",
    );
    await recovery.unroute("**/api");
    await recoverClick("Resume build");
    await recovery.getByText(/Logic checks passed/).waitFor();
    assert.ok(
      await recovery.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await recovery
      .getByLabel("New request", { exact: true })
      .fill("Plant nursery");
    await recoverClick("Plan an app");
    await recovery.getByLabel("Form name").fill("Seed ledger");
    await recovery.getByLabel("Field name 1").fill("Cost");
    await recovery.getByLabel("Field type 1").selectOption("number");
    await recovery.getByLabel("Sum field 1").check();
    await recoverClick("Add field");
    await recovery.getByLabel("Field name 2").fill("cost");
    await recoverClick("Review form");
    await recovery.getByText("Use a different name for each field.").waitFor();
    await recovery.getByLabel("Field name 2").fill("Seed");
    await recovery.getByLabel("Unique field 2").check();
    assert.ok(
      await recovery.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await recoverClick("Review form");
    await recoverClick("Edit form");
    assert.equal(
      await recovery.getByLabel("Field name 2").inputValue(),
      "Seed",
    );
    await recoverClick("Review form");
    await recoverClick("Build and test");
    await recovery.getByText(/Logic checks passed/).waitFor();
    await recovery.reload();
    await recovery.getByText("Build and tests complete").waitFor();
    await recoverClick("Verify again for download");
    const app = recovery.waitForEvent("download");
    await recoverClick("App file");
    const custom = path.join(home, "custom.html");
    await (await app).saveAs(custom);
    await recovery.route("https://example.test/", (route) =>
      route.fulfill({ path: custom, contentType: "text/html" }),
    );
    await recovery.goto("https://example.test/");
    await recovery.getByLabel("Cost").fill("12.5");
    await recovery.getByLabel("Seed").fill("Basil");
    await recoverClick("إضافة");
    await recovery.getByText("المجموع · 12.50").waitFor();
    await recovery.getByLabel("Cost").fill("6");
    await recovery.getByLabel("Seed").fill("Basil");
    await recoverClick("إضافة");
    await recovery.getByText(/موجود مسبقاً/).waitFor();
    await recovery.getByText("المجموع · 12.50").waitFor();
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
