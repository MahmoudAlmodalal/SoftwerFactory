// Run against a disposable project with the built Studio bundle.
const { chromium } = require("playwright-core");
const { spawn, execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "studio-fields-"));
  const project = path.join(home, "project");
  fs.mkdirSync(project);
  const env = { HOME: home, PATH: "/usr/bin:/bin" };
  const server = spawn("./agentc", ["studio", "--project", project], { env });
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (chunk) => resolve(chunk.toString().trim()));
      server.once("exit", () => reject(Error("Studio exited early")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    const page = await browser.newPage();
    page.setDefaultTimeout(7000);
    await page.addInitScript(() =>
      localStorage.setItem("studio-mode", "advanced"),
    );
    await page.goto(url);
    const click = (name) =>
      page.getByRole("button", { name, exact: true }).first().click();
    const field = (name) => page.getByLabel(name, { exact: true });
    await click("المشروع");
    await field("نوع العمل").selectOption({ label: "مشروع جديد" });
    assert.equal(await field("نوع العمل").inputValue(), "new");
    await field("اسم المشروع").fill("Shop");
    await click("EN");
    await click("Architecture");
    await page.getByRole("checkbox", { name: /Sequence/ }).check();
    await click("Add message");
    await field("Sender 1").fill("Client");
    await field("Message 1").fill("Requests");
    await field("Recipient 1").fill("Service");
    await page.getByRole("checkbox", { name: /ERD/ }).check();
    await click("Add relation");
    await field("First entity 1").fill("Customer");
    await field("Second entity 1").fill("Order");
    await field("Relationship 1").fill("places");
    await field("Cardinality 1").selectOption("||--|{");
    await click("Save draft");
    await page
      .getByRole("button", { name: "Discard draft", exact: true })
      .first()
      .waitFor();
    const state = JSON.parse(
      execFileSync("./agentc", ["config", "state", "--project", project], {
        env,
      }),
    );
    assert.deepEqual(state.doc.messages, [["Client", "Requests", "Service"]]);
    assert.deepEqual(state.doc.relations, [
      ["Customer", "||--|{", "Order", "places"],
    ]);
    await page.reload();
    await click("Architecture");
    assert.equal(await field("Sender 1").inputValue(), "Client");
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    console.log("Localized fields and visual diagram editing passed");
  } finally {
    server.kill();
    if (browser) await browser.close();
    fs.rmSync(home, { recursive: true, force: true });
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
