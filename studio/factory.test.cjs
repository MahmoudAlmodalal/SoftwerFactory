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
    for (const name of [
      "خطّط لبناء تطبيق",
      "تجهيز خطة للوكلاء",
      "تحرير الخطة في الاستوديو",
    ]) {
      await editor.getByRole("button", { name, exact: true }).click();
    }
    assert.equal(
      await editor.getByLabel("اسم المشروع", { exact: true }).inputValue(),
      goal,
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
