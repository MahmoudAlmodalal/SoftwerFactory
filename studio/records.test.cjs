const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn, execFileSync } = require("node:child_process");
const { createInterface } = require("node:readline");
const { chromium } = require("playwright-core");

const goal = "نظام مدرسة فيه طلاب ومدرسين وحضور وامتحانات وتقارير وصلاحيات";

function serve(folder) {
  const process = spawn("python3", [
    "-I",
    "-B",
    path.join(folder, "server.py"),
    "--json",
  ]);
  const ready = new Promise((resolve, reject) => {
    const lines = createInterface({ input: process.stdout });
    const timeout = setTimeout(
      () => reject(Error("Local server took too long")),
      8000,
    );
    process.once("exit", () => {
      clearTimeout(timeout);
      reject(Error("Local server stopped"));
    });
    lines.once("line", (line) => {
      clearTimeout(timeout);
      resolve(JSON.parse(line));
    });
  });
  return { process, ready };
}

async function run() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "factory-records-"));
  let service, browser;
  try {
    const { folder } = JSON.parse(
      execFileSync(
        "./agentc",
        ["factory", goal, "--fullstack", "--project", root],
        { encoding: "utf8", timeout: 30000 },
      ),
    );
    service = serve(folder);
    const { url, tokens } = await service.ready;
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const page = await browser.newPage({
      viewport: { width: 1280, height: 860 },
    });
    page.setDefaultTimeout(7000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      if (new URL(request.url()).origin !== url)
        errors.push("Non-local request");
      if (request.method() !== "GET" && request.headers()["x-factory"] !== "1")
        errors.push("Missing write header");
    });
    const button = (name) => page.getByRole("button", { name, exact: true });
    const click = (name) => button(name).click();
    const field = (name) => page.getByLabel(name, { exact: true });
    const text = (value) => page.getByText(value, { exact: true }).waitFor();
    const fits = async () =>
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    const login = async (role) => {
      await field("رمز الدخول").fill(tokens[role]);
      await click("دخول");
      await page
        .getByRole("heading", { name: "الطلاب", exact: true })
        .waitFor();
    };
    const saved = () => text("حُفظ السجل.");
    await page.goto(url);
    await field("رمز الدخول").fill("wrong");
    await click("دخول");
    await text("رمز الدخول غير صحيح");
    await login("admin");
    await click("إضافة سجل");
    await field("الاسم").fill("مريم");
    await field("الرمز").fill("S01");
    await click("حفظ");
    await saved();
    await page.reload();
    await text("مريم");
    await click("إضافة سجل");
    await field("الاسم").fill("رائد");
    await field("الرمز").fill("S01");
    await click("حفظ");
    await page.getByRole("dialog").getByText(/مكرر/).waitFor();
    await click("إلغاء");
    await click("تعديل");
    await field("الاسم").fill("مريم سالم");
    await click("حفظ");
    await text("مريم سالم");
    await field("البحث في السجلات").fill("أحمد");
    await page.getByText(/لا توجد نتائج/).waitFor();
    await field("البحث في السجلات").fill("سالم");
    await text("مريم سالم");
    await click("الحضور");
    await page.getByRole("heading", { name: "الحضور", exact: true }).waitFor();
    await click("إضافة سجل");
    await field("الطالب").selectOption({ index: 1 });
    await field("التاريخ").fill("2030-01-03");
    await field("الحالة").fill("حاضر");
    await click("حفظ");
    await text("حاضر");
    await page.setViewportSize({ width: 375, height: 840 });
    await fits();
    await click("التقارير");
    const report = page.getByRole("button", { name: /تقرير الطلاب/ });
    assert.equal(await report.locator("b").textContent(), "1");
    await fits();
    await report.click();
    await text("مريم سالم");
    await click("حذف");
    await click("تأكيد الحذف");
    await page.getByRole("dialog").getByText(/مرتبط/).waitFor();
    await click("إلغاء");
    await click("تسجيل الخروج");
    await login("viewer");
    await text("مريم سالم");
    for (const name of ["إضافة سجل", "حذف", "تعديل"])
      assert.equal(await button(name).count(), 0);
    await click("تسجيل الخروج");
    await login("editor");
    await button("تعديل").waitFor();
    assert.equal(await button("حذف").count(), 0);
    await click("تعديل");
    await field("الاسم").fill("سناء");
    await click("حفظ");
    await text("سناء");
    await fits();
    await click("تسجيل الخروج");
    await login("admin");
    await text("سناء");
    await click("الحضور");
    await text("حاضر");
    await click("حذف");
    await click("تأكيد الحذف");
    await text("حُذف السجل.");
    await click("الطلاب");
    await text("سناء");
    await click("حذف");
    await click("تأكيد الحذف");
    await text("حُذف السجل.");
    await click("التقارير");
    assert.equal(await report.locator("b").textContent(), "0");
    const create = async (section, values) => {
      await click(section);
      await page.getByRole("heading", { name: section, exact: true }).waitFor();
      await click("إضافة سجل");
      for (const [label, value] of Object.entries(values)) {
        if (typeof value === "number")
          await field(label).selectOption({ index: value });
        else await field(label).fill(value);
      }
      await click("حفظ");
      await saved();
    };
    await create("الطلاب", { الاسم: "نورا", الرمز: "S02" });
    await create("المدرسون", { الاسم: "ماجد", الرمز: "M01" });
    await create("الامتحانات", {
      العنوان: "اختبار الرياضيات",
      المدرس: 1,
      التاريخ: "2030-01-05",
    });
    await create("النتائج", { الطالب: 1, الامتحان: 1, الدرجة: "85.5" });
    await click("التقارير");
    const score = page.getByRole("button", { name: /تقرير النتائج/ });
    await score.getByText("الدرجة", { exact: true }).waitFor();
    await score.getByText(/المتوسط 85.5/).waitFor();
    await score.getByText(/المجموع 85.5/).waitFor();
    await fits();
    assert.deepEqual(errors, []);
    console.log(
      "Generated records app passed CRUD, permissions, search, references, reports and mobile checks",
    );
  } finally {
    await browser?.close();
    service?.process.kill();
    fs.rmSync(root, { recursive: true, force: true });
  }
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
