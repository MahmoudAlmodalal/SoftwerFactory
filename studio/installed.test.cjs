// Run from the repository root. Hosts, guard, acceptance provider and reviewer are synthetic.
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
  const options = { cwd, env: { HOME: home, PATH: "/usr/bin:/bin" } };
  const git = (...args) =>
    cp.execFileSync("git", args, options).toString().trim();
  const python = (file, args, data) =>
    JSON.parse(
      cp.execFileSync("python3", ["-B", file, ...args], {
        ...options,
        input: JSON.stringify(data),
      }),
    );
  const fixture = (action) =>
    python(path.resolve("tests/studio_browser_fixture.py"), [action]);
  const helper = (host) =>
    path.join(cwd, host, "skills/agentc/scripts/agentc.py");
  const config = (host, args, data) =>
    python(helper(host), ["config", ...args], data);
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
    python(path.resolve("setup_agentc.py"), [
      "install",
      "--apply",
      "--project",
      cwd,
    ]);
    const initial = config(".agents", ["status"]);
    const draft = config(
      ".agents",
      ["draft", "--etag", initial.etag, "--input", "-"],
      fixture("draft"),
    );
    assert.equal(draft.draft, true);
    const saved = config(".claude", ["save", "--etag", draft.etag]);
    assert.equal(saved.draft, false);
    assert.deepEqual(saved.saved, draft.doc);
    const { simulation } = config(".claude", ["simulate"]);
    assert.ok(simulation);
    server = cp.spawn("python3", ["-B", helper(".agents"), "studio", "--project", cwd], options);
    server.stderr.pipe(process.stderr);
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", (b) => resolve(b.toString().trim()));
      server.once("exit", () => reject(Error("Studio exited early")));
    });
    browser = await chromium.launch({
      executablePath: process.env.AGENTC_CHROMIUM,
    });
    page = await browser.newPage({ viewport: { width: 1420, height: 960 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const click = (name) =>
      page.getByRole("button", { name, exact: true }).click();
    const visible = (text) =>
      page.getByText(text, { exact: true }).first().waitFor();
    await page.addInitScript(() => localStorage.setItem("studio-mode", "advanced"));
    await page.goto(url);
    await click("EN");
    await click("Monitor");
    await visible("F-build · codex 40");
    const [start] = await Promise.all([
      page.waitForRequest((r) => r.postDataJSON()?.action === "run.start"),
      click("Confirm and start"),
    ]);
    assert.equal(start.postDataJSON().simulation, simulation);
    for (const operation of ["run", "agent"]) {
      await click("Review permissions");
      await visible(operation);
      await page.getByLabel("Grant duration").selectOption("run");
      await click("Approve");
      await visible("No pending requests.");
      await click("Monitor");
      await click("Resume");
    }
    await visible("host approval required");
    fixture("approve");
    await click("Resume");
    await visible("review");
    fixture("review");
    await click("Resume");
    await visible("Succeeded");
    await click("Preview change");
    await page
      .getByText(/\+after/)
      .filter({ visible: true })
      .waitFor();
    await click("Confirm review and request permission");
    await click("Approve once and create commit");
    const sha = await page.getByLabel("Commit SHA").inputValue();
    assert.match(sha, /^[a-f0-9]{40}$/);
    assert.equal(git("show", sha + ":x"), "after");
    assert.equal(git("rev-parse", sha + "^"), head);
    assert.equal(git("rev-parse", "HEAD"), head);
    assert.equal(git("show", ":x"), "original");
    assert.equal(fs.readFileSync(path.join(cwd, "x"), "utf8"), "original");
    assert.deepEqual(errors, []);
    console.log("Installed Studio handoff passed");
  } catch (e) {
    if (page)
      console.error((await page.locator("body").innerText()).slice(-1700));
    throw e;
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
