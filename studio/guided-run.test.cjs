// Installed first-run journey. All hosts, grants and private data are synthetic.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const cp = require("node:child_process");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-installed-"));
  const cwd = path.join(home, "project");
  fs.mkdirSync(cwd);
  const options = { cwd, env: { HOME: home, PATH: home + ":/usr/bin:/bin" } };
  const git = (...args) =>
    cp.execFileSync("git", args, options).toString().trim();
  const python = (...args) =>
    JSON.parse(cp.execFileSync("python3", ["-B", ...args], options));
  const fixture = (action) =>
    python(path.resolve("tests/studio_browser_fixture.py"), action, "guided");
  const helper = path.join(cwd, ".agents/skills/agentc/scripts/agentc.py");
  let browser, server, page;
  try {
    git("init", "-q");
    fs.writeFileSync(path.join(cwd, "x"), "original");
    git("add", "x");
    git(
      "-c",
      "user.name=test",
      "-c",
      "user.email=test@example.org",
      "commit",
      "-qm",
      "base",
    );
    const head = git("rev-parse", "HEAD");
    python(
      path.resolve("setup_agentc.py"),
      "install",
      "--apply",
      "--project",
      cwd,
    );
    fs.mkdirSync(path.join(home, ".config/agentc"), {
      recursive: true,
      mode: 0o700,
    });
    const objective = fixture("setup");
    const originalWorkflow = { nodes: [{ id: "existing", kind: "approval" }], edges: [] };
    const answers = path.join(cwd, ".agentc", "discovery", "answers.json");
    fs.mkdirSync(path.dirname(answers), { recursive: true });
    fs.writeFileSync(answers, JSON.stringify({studio:{workflow:originalWorkflow}}));
    server = cp.spawn(
      "python3",
      ["-B", helper, "studio", "--project", cwd],
      options,
    );
    server.stderr.pipe(process.stderr);
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (buf) => resolve(buf.toString().trim()));
      server.once("exit", () => reject(Error("Studio exited early")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    page = await browser.newPage({ viewport: { width: 1420, height: 960 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const button = (name) => page.getByRole("button", { name, exact: true });
    const click = (name) => button(name).click();
    const field = (name) => page.getByLabel(name, { exact: true });
    const visible = (text) =>
      page.getByText(text, { exact: true }).first().waitFor();
    await page.goto(url);
    await click("EN");
    await click("Direct run");
    await field("Task").fill(objective);
    await field("Host").selectOption("codex");
    await field("Model").selectOption("");
    await field("Token ceiling").fill("40");
    await click("Choose files");
    await page.getByRole("checkbox", { name: "x", exact: true }).check();
    await click("Check readiness");
    await click("Review request");
    assert.ok(await button("Save workflow").isDisabled());
    assert.deepEqual(JSON.parse(fs.readFileSync(answers)).studio.workflow,originalWorkflow);
    await page.getByRole("checkbox",{name:/Replace the existing workflow/}).check();
    await click("Save workflow");
    await button("Request run").waitFor();
    await page.reload();
    await button("Request run").waitFor();
    const { simulation } = python(helper, "config", "simulate");
    assert.ok(simulation);
    const [start] = await Promise.all([
      page.waitForRequest((r) => r.postDataJSON()?.action === "guided.start"),
      click("Request run"),
    ]);
    assert.equal(start.postDataJSON().simulation, simulation);
    for (const operation of ["run", "agent"]) {
      await click("Review permissions");
      await visible(operation);
      await field("Grant duration").selectOption("run");
      await click("Approve");
      await visible("No pending requests.");
      await click("Back to tasks");
      await click("Resume");
    }
    await button("Copy authorization request").waitFor();
    fixture("approve");
    await click("Recheck authorization");
    await click("Resume");
    await button("Check review").waitFor();
    assert.equal(await page.getByText(/\+after/).count(), 0);
    fixture("review");
    await click("Check review");
    await visible("Proposed patch");
    await page
      .getByText(/\+after/)
      .filter({ visible: true })
      .first()
      .waitFor();
    assert.equal(await button("Approve once and create commit").count(), 0);
    assert.equal(git("rev-parse", "HEAD"), head);
    assert.equal(git("show", ":x"), "original");
    assert.equal(fs.readFileSync(path.join(cwd, "x"), "utf8"), "original");
    assert.deepEqual(errors, []);
    console.log(
      "Guided request, host authorization and independent patch review passed",
    );
  } catch (error) {
    if (page)
      console.error((await page.locator("body").innerText()).slice(-1800));
    throw error;
  } finally {
    server?.kill();
    if (browser) await browser.close();
    fs.rmSync(home, { recursive: true });
  }
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
