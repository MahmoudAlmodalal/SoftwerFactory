// Run from the repository root against the built Studio. Only the coordinator
// is simulated, so the browser can exercise active jobs without launching a host.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");

async function testMonitor() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-monitor-"));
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
    const run = {
      id: "1200000000000000000-deadbeef1234",
      status: "running",
      revision: "v1",
      simulation: "hash",
      used: 700,
      reserved: 150,
      budget: 1000,
      messages: [],
      graph: {
        nodes: [
          {
            id: "build",
            kind: "agent",
            agent: "dev",
            host: "codex",
            title: "Update guides",
            paths: ["docs/guide.md"],
            attempts: 2,
            tokens: 700,
          },
          {
            id: "qa",
            kind: "agent",
            title: "Check links",
            paths: [],
            attempts: 1,
            tokens: 150,
          },
          {
            id: "gate",
            kind: "approval",
            title: "Publish guides",
            paths: [],
            attempts: 1,
            tokens: 0,
          },
        ],
        edges: [],
      },
      states: {
        build: {
          status: "success",
          attempt: 2,
          used: 700,
          output: {
            reason: "passed",
            objective: "Guide ready",
            patch: "--- a/docs/guide.md\n+++ b/docs/guide.md\n+Start",
            truncated: true,
          },
        },
        qa: { status: "running", attempt: 1, reserved: 150 },
        gate: { status: "pending", attempt: 0 },
      },
      events: [
        { type: "start", time: 1717000000 },
        { type: "running", node: "qa", time: 1717000001 },
      ],
    };
    const requests = [];
    await page.route("**/api", async (route) => {
      const data = route.request().postDataJSON();
      if (!data.action.startsWith("run.")) return route.continue();
      if (data.action === "run.list")
        return route.fulfill({
          json: [
            { id: run.id, status: run.status, revision: run.revision },
            { id: "older", status: "success", revision: "past" },
          ],
        });
      if (data.action === "run.status" && data.id === "older")
        return route.fulfill({
          json: {
            ...run,
            id: "older",
            status: "success",
            revision: "past",
            events: [
              { type: "success", detail: "Previous result", time: 1717000000 },
            ],
          },
        });
      if (data.action !== "run.status") requests.push(data);
      if (data.action === "run.pause") run.status = "paused";
      if (data.action === "run.resume") run.status = "waiting";
      if (data.action === "run.decide") {
        run.states.gate.status = "success";
        run.states.qa.status = "waiting";
        run.states.qa.approval = "request-123";
        run.used = 1000;
      }
      if (data.action === "run.stop") run.status = "stopped";
      if (data.action === "run.message")
        run.messages.push({
          ...data,
          simulation: run.simulation,
          time: 1717000040,
        });
      return route.fulfill({ json: run });
    });
    await page.addInitScript(() => localStorage.setItem("studio-mode", "advanced"));
    await page.goto(url);
    const button = (name) => page.getByRole("button", { name, exact: true });
    const click = (name) => button(name).click();
    const see = (text) =>
      page.getByText(text, { exact: true }).first().waitFor();
    await click("EN");
    await click("Monitor");
    await see("70% used");
    await see("150 reserved");
    await click("Inspect Update guides");
    await see("docs/guide.md");
    await see("Attempt 2 of 2");
    await page.getByText(/Guide ready/).waitFor();
    run.used = 900;
    run.reserved = 0;
    run.revision = "v2";
    run.status = "waiting";
    run.states.qa = { status: "success", attempt: 1, used: 200 };
    run.states.gate = { status: "waiting", attempt: 1, gate: true };
    run.events.push({
      type: "waiting",
      time: 1717000002,
      node: "gate",
      detail: "Review the links",
    });
    await see("90% used");
    await see("Review the links");
    await click("Pause");
    await click("Resume");
    await click("Approve Publish guides");
    await see("100% used");
    await see("request-123");
    await button("Review permissions").waitFor();
    const workspace = await page.evaluate(() => sessionStorage.getItem("workspace"));
    assert.ok(workspace);
    assert.deepEqual(requests, [
      { action: "run.pause", id: run.id, workspace },
      { action: "run.resume", id: run.id, workspace, revision: "v2" },
      {
        action: "run.decide",
        workspace,
        id: run.id,
        node: "gate",
        decision: "approve",
        revision: "v2",
      },
    ]);
    const message = page.getByLabel("Guidance", { exact: true });
    await page.getByLabel("@qa", { exact: true }).check();
    await message.fill("@dev review the copy");
    assert(await button("Send guidance").isDisabled());
    await message.fill("@qa check references");
    await click("Send guidance");
    await see("@qa check references");
    await page.getByLabel("@dev", { exact: true }).check();
    await message.fill("Both review chapter 2");
    await click("Send guidance");
    await see("Both review chapter 2");
    assert.deepEqual(
      requests.slice(-2).map((d) => d.targets.sort()),
      [["qa"], ["dev", "qa"]],
    );
    await page.setViewportSize({ width: 390, height: 844 });
    const fits = () =>
      page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
    assert(await fits());
    await click("عربي");
    await page
      .getByRole("heading", { name: "غرفة التحكم", level: 3 })
      .waitFor();
    assert(await fits());
    await click("EN");
    await click("Stop");
    await click("Confirm stop");
    await see("Stopped");
    await page.getByText("Proposed patch", { exact: true }).click();
    await see("Preview truncated");
    await page.getByText(/\+\+\+ b\/docs\/guide.md/).waitFor();
    await page.getByLabel("Run history", { exact: true }).selectOption("older");
    await see("Previous result");
    await button("Preview change").waitFor();
    assert(await fits());
    run.status = "unknown";
    run.revision = "v3";
    run.graph.nodes[1] = {
      id: "qa",
      kind: "github",
      title: "Open pull request",
      attempts: 1,
      paths: [],
      tokens: 0,
    };
    run.states.qa = { status: "unknown", reserved: 0, attempt: 1 };
    await page.getByLabel("Run history", { exact: true }).selectOption(run.id);
    await button("Record failure").waitFor();
    assert.equal(await button("Record success").count(), 0);
    console.log("Studio monitor passed");
    assert.deepEqual(errors, []);
  } finally {
    await browser?.close();
    server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
}
testMonitor().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
