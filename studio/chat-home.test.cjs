// Guided handoff uses the same draft read by the CLI, without invoking a host.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { spawn, execFileSync } = require("node:child_process");
const { chromium } = require("playwright-core");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-chat-"));
  const project = path.join(home, "My Project");
  const env = { HOME: home, PATH: "/usr/bin:/bin" };
  const file = path.join(project, ".agentc/discovery/answers.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const fixture = {
    name: "Studio",
    goal: "تسهيل إدارة المشاريع",
    features: [
      {
        id: "projects",
        title: "فتح مشروع من الجهاز",
        acceptance: "اختيار مجلد محلي وفتح المشروع دون إعادة تشغيل الخادم.",
      },
      {
        id: "search",
        title: "البحث عن مهمة",
        acceptance: "عرض النتائج المطابقة أثناء الكتابة.",
      },
      {
        id: "settings",
        title: "تخصيص إعدادات الفريق",
        acceptance: "حفظ تفضيلات الفريق للمشروع الحالي فقط.",
      },
      {
        id: "review",
        title: "مراجعة المسودة",
        acceptance: "مقارنة المسودة مع آخر نسخة محفوظة.",
      },
    ],
  };
  fs.writeFileSync(file, JSON.stringify(fixture));
  const server = spawn("./agentc", ["studio", "--project", project], { env });
  const cli = (...args) =>
    JSON.parse(
      execFileSync("./agentc", ["config", ...args, "--project", project], {
        env,
      }),
    );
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
      viewport: { width: 1360, height: 910 },
    });
    page.setDefaultTimeout(9000);
    // Never write to the system clipboard during tests.
    await page.addInitScript(() =>
      Object.defineProperty(navigator, "clipboard", {
        value: {
          writeText: async (text) => {
            if (window.rejectCopy) throw Error("denied");
            window.copied = text;
          },
        },
      }),
    );
    const errors = [],
      requests = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (req) => {
      if (req.url().endsWith("/api")) requests.push(req.postDataJSON().action);
    });
    const button = (name) => page.getByRole("button", { name, exact: true });
    const field = (name) => page.getByLabel(name, { exact: true });
    const screenshot = async (name) => {
      if (process.env.STUDIO_SCREENSHOTS)
        await page.screenshot({
          path: path.join(os.tmpdir(), "agentc-chat-" + name + ".png"),
        });
    };
    const fits = async () =>
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    await page.goto(url);
    await field("طلب جديد").waitFor();
    await screenshot("home");
    assert.equal(await page.locator(".quick-task").count(), 3);
    await button("عرض كل المهام").click();
    assert.equal(await page.locator(".quick-task").count(), 4);
    await button("حفظ ونسخ الطلب · فتح مشروع من الجهاز").click();
    await page.getByText(/تم نسخ الطلب/).waitFor();
    const state = cli("state");
    assert.ok(state.draft);
    assert.deepEqual(state.saved, fixture);
    const board = state.doc.studio.board;
    const last = board.cards.find((c) => c.id === board.lastMoved);
    assert.equal(last.column, "doing");
    assert.deepEqual(last.tasks, ["projects-build"]);
    const copied = await page.evaluate(() => window.copied);
    assert.ok(
      copied.includes(project) &&
        copied.includes(last.id) &&
        copied.includes(state.etag.slice(0, 12)),
    );
    await page.reload();
    await page.getByText("المهمة جاهزة للمحادثة").waitFor();
    await page.evaluate(() => (window.rejectCopy = true));
    const task = "حسّن البحث في الملفات\nواختبر النتائج الفارغة";
    await field("طلب جديد").fill(task);
    await field("طلب جديد").press("Control+Enter");
    await field("نص الطلب").waitFor();
    const saved = cli("state").doc.studio.board;
    assert.equal(saved.cards.length, board.cards.length + 1);
    assert.equal(
      saved.cards.find((c) => c.id === saved.lastMoved).description,
      task,
    );
    assert.ok((await field("نص الطلب").inputValue()).includes(saved.lastMoved));
    await page.setViewportSize({ width: 375, height: 812 });
    await fits();
    await screenshot("mobile");
    await button("EN").click();
    await field("New request").waitFor();
    await fits();
    await field("New request").fill("Keep this note");
    await button("Direct run").click();
    await field("Task").waitFor();
    await button("Agent chat").click();
    await field("New request").waitFor();
    assert.equal(await field("New request").inputValue(), "Keep this note");
    await button("Open board").click();
    await page
      .locator(".board-lane")
      .nth(1)
      .getByText("حسّن البحث في الملفات", { exact: true })
      .waitFor();
    await page.reload();
    assert.equal(await field("New request").inputValue(), "Keep this note");
    await page.route("**/api", (route) =>
      route.request().postDataJSON().action === "draft"
        ? route.fulfill({ status: 409, json: { error: "changed" } })
        : route.continue(),
    );
    await button("Save and copy request").click();
    await page.getByText("Concurrent changes", { exact: true }).waitFor();
    assert.equal(await field("New request").inputValue(), "Keep this note");
    assert.equal(cli("state").doc.studio.board.lastMoved, saved.lastMoved);
    assert.ok(
      !requests.some(
        (a) =>
          a === "save" ||
          a === "board.move" ||
          a.endsWith(".start") ||
          a.startsWith("permission."),
      ),
    );
    assert.deepEqual(errors, []);
    console.log(
      "Shared task, one-click handoff, CLI, clipboard fallback, Arabic and English mobile passed",
    );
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
