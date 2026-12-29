// Exercise two independent tabs against a disposable Studio server.
const { chromium } = require("playwright-core");
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "studio-projects-"));
  const alpha = path.join(home, "alpha");
  const beta = path.join(home, "beta");
  fs.mkdirSync(alpha);
  fs.mkdirSync(beta);
  const server = spawn("./agentc", ["studio", "--project", alpha], {
    env: { HOME: home, PATH: "/usr/bin:/bin" },
  });
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (chunk) => resolve(chunk.toString().trim()));
      server.once("exit", () => reject(Error("Server exited early")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const context = await browser.newContext({
      viewport: { width: 1300, height: 850 },
    });
    await context.addInitScript(() =>
      localStorage.setItem("studio-mode", "advanced"),
    );
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.setDefaultTimeout(8000);
    const button = (name) =>
      page.getByRole("button", { name, exact: true }).first();
    const click = (name) => button(name).click();
    const field = (name) => page.getByLabel(name, { exact: true });
    const project = (name) =>
      page.locator(".project-link").filter({ hasText: name });
    const fits = async () =>
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    await page.goto(url);
    await click("الإعدادات");
    await field("بحث في المشاريع").fill("alpha");
    await fits();
    if (process.env.STUDIO_SCREENSHOTS)
      await page.screenshot({ path: path.join(home, "ar.png") });
    await click("English");
    await click("Dark");
    await page.waitForSelector("html[data-theme=dark]");
    await field("Search projects").clear();
    await click("Pin alpha");
    await button("Unpin alpha").waitFor();
    await field("Default project").selectOption(alpha);
    await click("Project");
    await field("Project name").fill("Alpha draft");
    const other = await context.newPage();
    await other.goto(url);
    await other
      .getByRole("button", { name: "Switch project · alpha" })
      .waitFor();
    await click("Switch project · alpha");
    await click("Open existing project");
    await field("Folder path").fill(beta);
    await click("Open project");
    await page
      .locator("dialog[open]")
      .last()
      .getByRole("button", { name: "Cancel" })
      .click();
    await click("Open project");
    await click("Save draft and continue");
    await button("Switch project · beta").waitFor();
    assert.equal(await field("Mode").inputValue(), "existing");
    assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
    await field("Project name").fill("Beta draft");
    await click("Save draft");
    await page.getByText("Project updated", { exact: true }).waitFor();
    await click("Switch project · beta");
    await project("alpha").click();
    await button("Switch project · alpha").waitFor();
    await click("Project");
    assert.equal(await field("Project name").inputValue(), "Alpha draft");
    await field("Project name").fill("Do not save");
    await click("Settings");
    await click("Open existing project");
    await field("Folder path").fill(path.join(home, "missing"));
    await click("Open project");
    await click("Discard local changes and continue");
    await page.locator("dialog [role=alert]").waitFor();
    await click("Cancel");
    await click("Project");
    assert.equal(await field("Project name").inputValue(), "Do not save");
    await click("Settings");
    await project("beta").click();
    await click("Discard local changes and continue");
    await button("Switch project · beta").waitFor();
    await click("Project");
    assert.equal(await field("Project name").inputValue(), "Beta draft");
    await other
      .getByRole("button", { name: "Switch project · alpha" })
      .waitFor();
    await click("Settings");
    await field("Default project").waitFor();
    assert.equal(await field("Default project").inputValue(), alpha);
    await field("Default template").selectOption({
      label: "python-project · v1",
    });
    await field("New project token limit").fill("5000");
    await click("Save defaults");
    await page.getByText("Defaults saved", { exact: true }).waitFor();
    if (process.env.STUDIO_SCREENSHOTS)
      await page.screenshot({ path: path.join(home, "en.png") });
    await page.setViewportSize({ width: 375, height: 760 });
    await fits();
    await click("Create new project");
    await field("Parent folder").fill(home);
    await field("New folder name").fill("gamma");
    await click("Create and open");
    await field("Mode").waitFor();
    assert.equal(await field("Mode").inputValue(), "new");
    assert.equal(await field("Project name").inputValue(), "gamma");
    const draft = JSON.parse(
      fs.readFileSync(path.join(home, "gamma/.agentc/studio/draft.json")),
    ).doc;
    assert.equal(draft.routing.tokens, 5000);
    assert.equal(draft.studio.template.name, "python-project");
    await click("Menu");
    await click("Settings");
    page.once("dialog", (d) => d.accept());
    await click("Remove from list beta");
    await project("beta").waitFor({ state: "detached" });
    assert.ok(fs.existsSync(path.join(beta, ".agentc/studio/draft.json")));
    await click("العربية");
    await button("فاتح").waitFor();
    await fits();
    if (process.env.STUDIO_SCREENSHOTS)
      await page.screenshot({ path: path.join(home, "mobile.png") });
    assert.deepEqual(errors, []);
    console.log("Studio project switching passed");
  } finally {
    server.kill();
    await browser?.close();
    if (process.env.STUDIO_SCREENSHOTS) console.log(home);
    else fs.rmSync(home, { recursive: true, force: true });
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
