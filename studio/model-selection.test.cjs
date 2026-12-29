// Exercise the Arabic Agents page with both current and already-running Studio servers.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn, execFileSync } = require("node:child_process");
const { chromium } = require(require.resolve("playwright-core", {
  paths: [__dirname, path.join(os.homedir(), ".cache", "agentc-tools")],
}));

async function check(browser, legacy) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "studio-select-"));
  const project = path.join(home, "demo");
  const expected = {
    agy: "gemini-4-neon-high",
    codex: "gpt-6.2-sol",
    opencode: "opencode/deepseek-v4.1-flash-free",
  };
  const folder = path.join(project, ".agentc", "discovery");
  fs.mkdirSync(folder, { recursive: true });
  const saved = path.join(folder, "answers.json");
  fs.writeFileSync(saved, JSON.stringify({
    routing: {allowed: Object.keys(expected), models: {
      agy: "gemini-4-neon-low", opencode: "opencode/mimo-v2.6-flash-free",
    }},
  }));
  for (const host of Object.keys(expected))
    fs.writeFileSync(path.join(home, host), "#!/bin/sh\nexit 1\n", {mode: 0o700});
  const env = {HOME: home, PATH: home + ":/usr/bin:/bin"};
  const server = spawn("./agentc", ["studio", "--project", project], {env});
  const page = await browser.newPage({viewport: {width: 1340, height: 900}});
  const errors = [];
  page.on("pageerror", err => errors.push(err.message));
  page.setDefaultTimeout(9000);
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", line => resolve(String(line).trim()));
      server.once("exit", () => reject(Error("Server failed")));
    });
    if (legacy) await page.route("**/api", async route => {
      if (route.request().postDataJSON().action !== "state") return route.continue();
      const response = await route.fetch();
      const json = await response.json();
      delete json.meta.modelCatalog;
      await route.fulfill({response, json});
    });
    const agents = page.getByRole("button", { name: "الوكلاء", exact: true });
    const selector = host => page.locator(".agent-choice").filter({
      has: page.getByText(host, {exact: true}),
    }).getByRole("combobox");
    await page.goto(url);
    await agents.click();
    for (const [host, model] of Object.entries(expected)) {
      const field = selector(host);
      await field.selectOption(model);
      assert.equal(await field.inputValue(), model);
    }
    const toggle = page.getByRole("checkbox", {name: "agy", exact: true});
    await toggle.uncheck();
    await toggle.check();
    assert.equal(await selector("agy").inputValue(), expected.agy);
    for (const width of [1340, 900, 390]) {
      await page.setViewportSize({width, height: 900});
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      for (const host of Object.keys(expected)) {
        const box = await selector(host).boundingBox();
        assert(box && box.width >= 160 && box.x >= 0 && box.x + box.width <= width);
      }
    }
    await page.setViewportSize({width: 1340, height: 900});
    const response = page.waitForResponse(r => r.url().endsWith("/api") &&
      r.request().postDataJSON().action === "save");
    await page.getByRole("button", {name: "حفظ التعديلات", exact: true}).click();
    assert.equal((await response).status(), 200);
    assert.deepEqual(JSON.parse(fs.readFileSync(saved, "utf8")).routing.models, expected);
    const preview = JSON.parse(execFileSync("./agentc", ["--project", project, "--preview-plan"], {env}));
    assert.deepEqual(preview.phase2.team.models, expected);
    await page.reload();
    await agents.click();
    for (const [host, model] of Object.entries(expected))
      assert.equal(await selector(host).inputValue(), model);
    assert.deepEqual(errors, []);
    console.log("Arabic selection, save & reload passed", legacy ? "legacy" : "current");
  } finally {
    await page.close();
    server.kill();
    fs.rmSync(home, {recursive: true, force: true});
  }
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.AGENTC_CHROMIUM});
  try {
    await check(browser, true);
    await check(browser, false);
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
