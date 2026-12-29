// Run from the repository root against the built Studio.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-workflow-"));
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
    page.setDefaultTimeout(5000);
    await page.addInitScript(() => localStorage.setItem("studio-mode", "advanced"));
    await page.goto(url);
    const button = (name) => page.getByRole("button", { name, exact: true });
    const click = (name) => button(name).click();
    const field = (name) => page.getByLabel(name, { exact: true });
    await click("EN");
    await click("Workflow");
    await click("Add agent");
    await field("Host").selectOption("agy");
    await field("Model").selectOption("gemini-4-neon-low");
    await field("Host").selectOption("codex");
    assert.equal(await field("Model").inputValue(), "");
    await field("Node title").fill("Prepare patch");
    await field("Prompt").fill("Update docs");
    await click("Add approval");
    await click("Prepare patch");
    assert.equal(await field("Prompt").inputValue(), "Update docs");
    await field("Prompt template").waitFor();
    await page.getByText("Execution permissions", { exact: true }).click();
    await page
      .getByRole("combobox", { name: "Scope" })
      .selectOption("elementPermissions");

    // Move a node at a non-default zoom, then wire the two ports.
    await click("Zoom out");
    const start = await button("Prepare patch").boundingBox();
    await page.mouse.move(start.x + 30, start.y + 30);
    await page.mouse.down();
    await page.mouse.move(start.x + 40, start.y + 140, { steps: 10 });
    await page.mouse.up();
    const end = await button("Prepare patch").boundingBox();
    assert.ok(Math.abs(end.y - start.y - 110) < 10);
    await button("Output of Prepare patch").dragTo(button("Input of Approval"));
    await click("Prepare patch");
    await button("Disconnect approval-1").waitFor();
    await click("Approval");
    await field("Route").selectOption("failure");
    await field("Connect to").selectOption("agent-1");
    await field("Repair limit").fill("2");
    await click("Connect");
    await button("Disconnect agent-1").waitFor();
    await click("Disconnect agent-1");
    assert.equal(await button("Disconnect agent-1").count(), 0);
    await click("Save draft");
    await button("Discard draft").waitFor();
    await page.reload();
    await page.getByRole("button", { name: /^(EN|عربي)$/ }).waitFor();
    if (await button("EN").count()) await click("EN");
    await click("Workflow");
    await click("Prepare patch");
    await button("Disconnect approval-1").waitFor();
    assert.equal(await field("Prompt").inputValue(), "Update docs");

    // Removing the forward route also removes the now-invalid repair loop.
    await click("Output of Approval");
    await click("Input of Prepare patch");
    await button("Disconnect agent-1").waitFor();
    await click("Prepare patch");
    await click("Disconnect approval-1");
    await click("Approval");
    assert.equal(await button("Disconnect agent-1").count(), 0);

    await click("Add group");
    await field("Node title").fill("Deployment");
    await click("Open group");
    await click("Add code");
    const code = page.getByRole("textbox", { name: "Code", exact: true });
    await code.fill("output = data");
    await click("Root workflow");
    await click("Deployment");
    await click("Save as element");
    await click("Insert Deployment");
    await click("Open group");
    await click("Code");
    assert.equal(await code.inputValue(), "output = data");
    await click("Root workflow");
    await click("Add condition");
    await field("Fact").fill("qa.complete");
    await field("Operator").selectOption("exists");
    await field("Route").selectOption("yes");
    await field("Connect to").selectOption("agent-1");
    await click("Connect");
    await field("Connect to").selectOption("group-1");
    await click("Connect");
    await button("Disconnect agent-1").waitFor();
    await button("Disconnect group-1").waitFor();
    // A second edge to the same destination would invalidate the graph.
    assert.equal(
      await field("Connect to").locator("option[value=agent-1]").count(),
      0,
    );
    await click("Fit to view");
    await click("Delete node");
    assert.equal(await button("Condition").count(), 0);
    await click("Add api");
    await field("Connector ID").fill("local-test");
    await click("Add check");
    await field("Phase").selectOption("post");
    await click("Add github");
    await field("Operation").selectOption("pr");
    await field("Branch").fill("feature/test");
    await click("Add review");
    await field("Attempts").fill("2");
    await page.getByText("Workflow settings", { exact: true }).click();
    await field("Parallel limit").fill("3");
    await click("Save workflow as element");
    await button("Insert Workflow").waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    await click("عربي");
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      true,
    );
    assert.deepEqual(errors, []);
    console.log("Workflow browser checks passed");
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
