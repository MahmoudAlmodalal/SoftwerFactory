// A move to In progress must never leave the operator guessing whether a run began.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

async function test() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "studio-board-"));
  const project = path.join(home, "example");
  fs.mkdirSync(project);
  fs.writeFileSync(path.join(project, "app.py"), "");
  fs.writeFileSync(path.join(home, "codex"), "#!/bin/sh\nexit 1\n", {
    mode: 0o700,
  });
  const answers = path.join(project, ".agentc/discovery/answers.json");
  fs.mkdirSync(path.dirname(answers), { recursive: true });
  fs.writeFileSync(
    answers,
    JSON.stringify({
      name: "Example",
      goal: "تحسين البحث",
      diagrams: "none",
      features: [
        {
          id: "search",
          title: "البحث في النتائج",
          acceptance: "Find an item",
          allowed_paths: ["app.py"],
        },
      ],
    }),
  );
  const server = spawn("./agentc", ["studio", "--project", project], {
    env: { HOME: home, PATH: home + ":/usr/bin:/bin" },
  });
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (line) => resolve(line.toString().trim()));
      server.once("exit", () => reject(Error("Server exited early")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const page = await browser.newPage();
    page.setDefaultTimeout(6500);
    const button = (name) => page.getByRole("button", { name, exact: true });
    const field = (name) => page.getByLabel(name, { exact: true });
    const requests = [];
    page.on("request", (req) => {
      if (req.url().endsWith("/api")) requests.push(req.postDataJSON().action);
    });
    await page.goto(url);
    await button("لوحة المهام").click();
    await button("بطاقة جديدة").click();
    await field("العنوان").fill("تحسين البحث");
    await field("نقل إلى").selectOption("doing");
    await page
      .locator(".board-lane")
      .nth(1)
      .getByText("تحسين البحث", { exact: true })
      .waitFor();
    const starts = requests.filter(
      (x) => x === "run.start" || x === "guided.start",
    );
    assert.equal(starts.length, 0);
    const start = page.getByRole("button", { name: /^حفظ وطلب التشغيل/ });
    await page.getByText(/نفّذ آخر بطاقة نقلتها/).waitFor();
    await page.locator(".run-setup > details > summary").click();
    await start.waitFor();
    assert.ok(await start.isDisabled());
    await page.getByText(/لم تتحدد الملفات/).waitFor();
    const build = page
      .locator(".board-card")
      .filter({ hasText: "نفّذ الميزة" });
    const doing = page.locator(".board-lane").nth(1);
    await build.dragTo(doing);
    await doing.getByText(/نفّذ الميزة/).waitFor();
    await page.getByText(/نفّذ آخر بطاقة نقلتها/).waitFor();
    if (process.env.STUDIO_SCREENSHOTS)
      await page.screenshot({
        path: path.join(os.tmpdir(), "studio-board-chat.png"),
      });
    await page.locator(".run-setup > details > summary").click();
    await page.getByText("متطلب سابق", { exact: true }).waitFor();
    await page
      .locator(".run-setup code")
      .filter({ hasText: "app.py" })
      .waitFor();
    await page.getByText(/نفّذ آخر بطاقة نقلتها/).waitFor();
    await page.getByText(/التنفيذ المباشر للوكيل غير جاهز/).waitFor();
    const shared = JSON.parse(
      fs.readFileSync(path.join(project, ".agentc/studio/draft.json")),
    ).doc.studio.board;
    assert.deepEqual(
      shared.cards.find((c) => c.id === shared.lastMoved).tasks,
      ["search-build"],
    );
    assert.equal(JSON.parse(fs.readFileSync(answers)).studio, undefined);
    await page.waitForSelector(".run-setup .primary:enabled");
    if (process.env.STUDIO_SCREENSHOTS)
      await page.screenshot({
        path: path.join(os.tmpdir(), "studio-board-moved.png"),
      });
    await page.setViewportSize({ width: 390, height: 850 });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await page.setViewportSize({ width: 1280, height: 840 });
    assert.ok(!requests.includes("run.start"));
    const result = page.waitForResponse(
      (r) =>
        r.url().endsWith("/api") &&
        r.request().postDataJSON().action === "run.start",
    );
    await start.click();
    const run = await (await result).json();
    assert.equal(run.status, "waiting");
    const saved = JSON.parse(fs.readFileSync(answers));
    assert.equal(saved.studio.workflow.nodes[0].kind, "approval");
    assert.deepEqual(saved.studio.workflow.nodes[1].paths, ["app.py"]);
    assert.equal(saved.studio.workflow.budget, 4000);
    assert.equal(requests.filter((a) => a === "run.start").length, 1);
    console.log(
      "Moved standalone and plan cards, reviewed scope and requested one run awaiting approval",
    );
  } finally {
    await browser?.close();
    server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
}
test().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
