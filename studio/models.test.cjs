// Disposable Studio project with synthetic CLI detection. No real subscriptions.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn, execFileSync } = require("node:child_process");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-models-"));
  const project = path.join(home, "project");
  fs.mkdirSync(project);
  for (const host of ["codex", "agy", "opencode"]) {
    fs.writeFileSync(path.join(home, host), "#!/bin/sh\nexit 1\n", {
      mode: 0o700,
    });
  }
  const env = { ...process.env, HOME: home, PATH: home + ":/usr/bin:/bin" };
  execFileSync("./agentc", ["--project", project, "--input", "-", "--save"], {
    env,
    input: JSON.stringify({
      studio: {
        agents: { dev: { title: "Dev", host: "claude", model: "sonnet" } },
        routing: { models: { claude: "haiku" } },
      },
    }),
  });
  const server = spawn("./agentc", ["studio", "--project", project], { env });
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
    const page = await browser.newPage();
    page.setDefaultTimeout(10000);
    const button = (name) =>
      page.getByRole("button", { name, exact: true }).first();
    await page.addInitScript(() => localStorage.setItem("studio-mode", "advanced"));
    await page.goto(url);
    await button("EN").click();
    await button("Agents").click();
    const inherited = page
      .locator(".line.row")
      .filter({
        has: page.getByText("claude", { exact: true }),
      })
      .getByRole("combobox");
    assert.match(
      await inherited.locator("option:checked").innerText(),
      /Inherited.*haiku/,
    );
    await inherited.selectOption("opus");
    await inherited.selectOption("");
    assert.match(
      await inherited.locator("option:checked").innerText(),
      /Inherited.*haiku/,
    );
    const agy = page
      .locator(".line.row")
      .filter({ has: page.getByText("agy", { exact: true }) });
    const toggle = agy.getByRole("checkbox");
    const model = agy.getByRole("combobox");
    const developer = page.getByRole("combobox", { name: /^Developer →/ });
    await toggle.check();
    await developer.waitFor();
    const available = () =>
      developer.locator("option:enabled").allTextContents();
    assert.ok((await available()).includes("codex"));
    assert.ok(!(await available()).includes("agy"));
    assert.ok(!(await available()).includes("opencode"));
    await agy.getByText(/excluded.*select a model/i).waitFor();
    await model.selectOption("gemini-4-neon-low");
    await developer.selectOption("agy");
    await toggle.uncheck();
    await page
      .getByText(/Developer.*agy.*unavailable.*suggested fallback.*codex/i)
      .first()
      .waitFor();
    await button("Save draft").click();
    await button("Discard draft").waitFor();
    await page.reload();
    await button("Agents").click();
    await toggle.check();
    assert.equal(await model.inputValue(), "gemini-4-neon-low");
    await page.getByRole("combobox", { name: "Developer → agy" }).waitFor();
    assert.equal(await developer.inputValue(), "agy");
    await button("Profiles").click();
    const host = page.getByRole("combobox", { name: "Host", exact: true });
    const choice = page.getByRole("combobox", { name: "Model", exact: true });
    await host.selectOption("claude");
    await choice.selectOption("sonnet");
    await host.selectOption("codex");
    assert.equal(await choice.inputValue(), "");
    assert.equal(await choice.locator('option[value="sonnet"]').count(), 0);
    await button("Workflow").click();
    await button("Add agent").click();
    await page
      .getByLabel("Assigned agent", { exact: true })
      .selectOption("dev");
    assert.match(
      await choice.locator("option:checked").innerText(),
      /Inherited.*sonnet/,
    );
    await host.selectOption("codex");
    assert.equal(
      await choice.locator("option:checked").innerText(),
      "Tool default",
    );
    console.log("Model exclusion, fallback and draft restoration passed");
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
