// Run from the repository root with the same Chromium setup as test.cjs.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-journey-"));
  const project = path.join(home, "agentc");
  fs.mkdirSync(project);
  for (const file of ["README.md", "agentc", "docs/adr"])
    fs.cpSync(file, path.join(project, file), { recursive: true });
  const server = spawn("./agentc", ["studio", "--project", project], {
    env: { ...process.env, HOME: home },
  });
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (buf) => resolve(buf.toString().trim()));
      server.once("exit", () => reject(Error("Studio exited early")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const page = await browser.newPage({
      viewport: { width: 1360, height: 920 },
    });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.setDefaultTimeout(10000);
    const click = (name) =>
      page.getByRole("button", { name, exact: true }).click();
    const field = (name) => page.getByLabel(name, { exact: true });
    const visible = (text) => page.getByText(text, { exact: true }).waitFor();
    const fits = async (title) => {
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        title,
      );
    };
    await page.addInitScript(() => localStorage.setItem("studio-mode", "advanced"));
    await page.goto(url);
    await click("EN");

    // Pin a prompt and verify that editing the library leaves this project on v1.
    await click("Profiles");
    await click("Prompts");
    await field("Profile ID").fill("review");
    await field("Title").fill("Review scope");
    await field("Prompt with variables like {{name}}").fill("Review {{name}}");
    await click("Save version");
    await visible("Saved in library · review v1");
    await click("Preview pin");
    await click("Pin to project");
    await field("Title").fill("New scope");
    await click("Save version");
    await visible("Saved in library · review v2");
    await visible("Review scope · review · v1");
    await fits("Profiles");

    // Split a task and use the parent filter to find both subtasks.
    await click("Board");
    await click("New card");
    await field("Title").fill("Review translations");
    await page.getByText(/^Plan tasks, split and merge/).click();
    await field("One title per line, distribute tasks in order").fill(
      "Check Arabic\nCheck English",
    );
    await click("Split");
    await field("Children of").selectOption({ label: "Review translations" });
    await visible("Check Arabic");
    await visible("Check English");
    await fits("Board");
    await click("Save draft");
    await visible("Discard draft");
    await page.reload();
    await click("Board");
    await visible("Check Arabic");
    await visible("Check English");

    // Deny a real preparation request and ensure retrying cannot run the tool.
    await click("Quality");
    await visible("conflicts");
    await click("Add");
    await click("Prepare local tool");
    await visible(".agentc/checks/conflicts.py");
    await fits("Quality");
    await click("Approvals");
    await visible(".agentc/checks/conflicts.py");
    await fits("Approvals");
    assert.equal(await field("Grant duration").inputValue(), "once");
    await click("Deny");
    await visible("No pending requests.");
    await click("Quality");
    await click("Prepare local tool");
    await page.getByRole("heading", { name: /Permission denied/ }).waitFor();

    // Review GitHub settings offline without requesting execution.
    await click("GitHub");
    await field("Enable GitHub for this project").check();
    await field("Repository (owner/repo)").fill("example/studio-test");
    await click("Review offline");
    await visible("Request approval");
    await page.getByText(/"repo": "example\/studio-test"/).waitFor();
    await fits("GitHub");

    // Navigate in Arabic on a phone, with populated project data.
    await page.setViewportSize({ width: 390, height: 844 });
    await click("عربي");
    await page.locator('html[dir="rtl"][lang="ar"]').waitFor();
    await fits("GitHub");
    for (const [title, content, tab] of [
      ["فحوص الجودة", "1. conflicts"],
      ["الموافقات", "لا توجد طلبات معلقة."],
      ["لوحة المهام", "Check Arabic"],
      ["مكتبة الوكلاء", "Review scope · review · v1", "التعليمات"],
    ]) {
      await click("القائمة");
      await click(title);
      if (tab) await click(tab);
      await visible(content);
      await fits(title);
    }
    assert.deepEqual(errors, []);
    console.log("Studio journey passed");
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
