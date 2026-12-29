// Run from the repository root against a disposable copy of AgentC's project markers.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const cp = require("node:child_process");

async function run() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "agentc-studio-"));
  const project = path.join(home, "agentc");
  fs.mkdirSync(project);
  for (const file of ["README.md", "agentc", "docs/adr"])
    fs.cpSync(file, path.join(project, file), { recursive: true });
  const env = { ...process.env, HOME: home, PATH: "/usr/bin:/bin" };
  const server = cp.spawn("./agentc", ["studio", "--project", project], {
    env,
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
    await page.addInitScript(() =>
      localStorage.setItem("studio-mode", "advanced"),
    );
    await page.goto(url);
    const button = (name) =>
      page.getByRole("button", { name, exact: true }).first();
    const click = (name) => button(name).click();
    const input = (name) => page.getByLabel(name, { exact: true });
    await click("EN");
    await click("Templates");
    await click("Compare");
    await click("Apply to draft");
    await click("Project");
    await input("Project name").fill("AgentC");
    await input("Mode").selectOption("feature");
    await input("Goal").fill("Compare two plans");
    await input("Does the CLI change?").selectOption("yes");
    await input("Which existing commands must remain compatible?").fill(
      "doctor, --preview-plan",
    );
    await click("Architecture");
    await click("None");
    await click("Budget");
    await input("Total token ceiling").fill("9000");
    await click("Plan");
    await page.getByText("cli-docs", { exact: true }).first().waitFor();
    await click("Save draft");
    await button("Discard draft").waitFor();
    await click("Save changes");
    await click("Generate plan");
    await page.locator(".note").filter({ hasText: "revision-" }).waitFor();
    const cli = (args, data) =>
      JSON.parse(
        cp.execFileSync("./agentc", [...args, "--project", project], {
          env,
          input: JSON.stringify(data),
        }),
      );
    const plan = cli(["--preview-plan"]);
    assert.equal(plan.phase2.backlog.tasks.length, 9);
    assert.equal(plan.phase2.team.token_limit, 9000);
    assert.equal(plan.phase2.backlog.features.at(-1).id, "cli-docs");
    const beforeChat = cli(["config", "status"]);
    cli(["config", "draft", "--input", "-", "--etag", beforeChat.etag], {
      goal: "Review this proposed outcome",
      users: "Studio operators",
    });
    await click("Overview");
    await click("Review draft");
    await page
      .getByText("Review this proposed outcome", { exact: true })
      .first()
      .waitFor();
    await page.getByText("Studio operators", { exact: true }).first().waitFor();
    assert.equal(cli(["config", "state"]).draft, true);
    assert.notEqual(
      cli(["config", "state"]).saved.goal,
      "Review this proposed outcome",
    );
    const { etag } = cli(["config", "status"]);
    await click("Project");
    await input("Goal").fill("My update");
    cli(["config", "draft", "--input", "-", "--etag", etag], {
      goal: "Conversation edit",
    });
    await page.getByText("Concurrent changes").waitFor();
    await click("Load latest version");
    assert.equal(await input("Goal").inputValue(), "Conversation edit");
    await click("Discard draft");
    await page.locator(".status", { hasText: "Synced" }).waitFor();
    for (const title of [
      "Overview",
      "Project",
      "Interview",
      "Rules",
      "Agents",
      "Skills",
      "Plan",
      "Architecture",
      "Budget",
      "Templates",
      "History",
      "Review",
    ]) {
      await click(title);
      await page.setViewportSize({ width: 390, height: 844 });
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        true,
        title,
      );
      await page.setViewportSize({ width: 1360, height: 920 });
    }
    await click("Agents");
    const codex = page.locator(".line.row").filter({
      has: page.getByText("codex", { exact: true }),
    });
    await codex.getByRole("checkbox").check();
    const model = codex.getByRole("combobox", { name: "Model" });
    await model.selectOption("gpt-6.2-sol");
    await click("Refresh models");
    await page
      .getByRole("status")
      .filter({ hasText: "Model lists updated" })
      .waitFor();
    assert.equal(await model.inputValue(), "gpt-6.2-sol");
    await click("Save draft");
    await button("Discard draft").waitFor();
    assert.equal(
      cli(["config", "state"]).doc.routing.models.codex,
      "gpt-6.2-sol",
    );
    assert.deepEqual(errors, []);
    console.log("Studio browser checks passed");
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
