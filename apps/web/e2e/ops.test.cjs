// Phase-2 walkthrough: surge assessment, twin studio, simulation lab, governed proposal.
// Each viewport gets its own API server because the governance flow changes tenant state
// (mode, an executed proposal, the synthetic target) and must start from a fresh store.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { chromium } = require("playwright");
const { startServer, watchPage, SCREENSHOTS } = require("./helper.cjs");

async function goTo(page, name) {
  const toggle = page.getByRole("button", { name: "Menu" });
  if (await toggle.isVisible()) await toggle.click();
  await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name, exact: true }).click();
}

async function noHorizontalOverflow(page, where) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(overflow <= 1, `${where}: page scrolls horizontally by ${overflow}px`);
}

async function shot(page, shots, name) {
  if (!shots) return;
  await page.evaluate(() => { window.scrollTo(0, 0); if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); });
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SCREENSHOTS, name), fullPage: true });
}

async function identity(page, token) {
  await page.getByLabel("Demo identity").selectOption(token);
  await page.locator(".identity-who").filter({ hasText: token.endsWith("approver") ? "approver" : token.endsWith("operator") ? "operator" : "roles analyst" }).waitFor();
}

async function walkthrough(viewport, shots) {
  const server = await startServer();
  const browser = await chromium.launch();
  fs.mkdirSync(SCREENSHOTS, { recursive: true });
  try {
    const context = await browser.newContext({ viewport, deviceScaleFactor: 2 });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    // The only failures allowed are the refusals this test provokes and asserts on:
    //   403 on PUT /v1/governance          — an analyst, and later the agent, changing the mode
    //   403 on POST /v1/proposals/{id}/review — the agent and the operator trying to approve
    //   409 on POST /v1/proposals/{id}/resume — resuming a proposal that has nothing to resume
    const problems = watchPage(page, (kind, textValue) =>
      (/\b403\b/.test(textValue) && /\/v1\/(governance|proposals\/[^/]+\/review)(\s|$)/.test(textValue)) ||
      (/\b409\b/.test(textValue) && /\/v1\/proposals\/[^/]+\/resume(\s|$)/.test(textValue)));

    // ---- 1. start page: assess the surge and reach a stated decision
    await page.goto(server.baseURL + "/");
    await page.getByRole("heading", { level: 1, name: "Can we absorb the next booking surge?" }).waitFor();
    await page.getByRole("img", { name: /Booking demand: observed and projected, in requests\/s/ }).waitFor();
    await page.getByText("projected (dashed)").first().waitFor();
    await page.getByTestId("forecast-vintage").filter({ hasText: "2026-01-01 10:39" }).waitFor();
    assert.equal(await page.getByTestId("verdict").count(), 0, "no decision is shown before the user asks for one");
    await page.getByRole("button", { name: "Assess the surge" }).click();
    await page.getByText(/Surge assessment: (queued|running|succeeded)/).first().waitFor();
    const verdict = page.getByTestId("verdict");
    await verdict.waitFor({ timeout: 90000 });
    const verdictText = await verdict.innerText();
    assert.match(verdictText, /Not with 4 replicas/);
    assert.match(verdictText, /8 replicas/);
    assert.match(verdictText, /first step 4→5/);
    assert.match(verdictText, /synthetic simulation/);
    const objectives = page.getByRole("region", { name: /Service objectives and simulated outcomes/ });
    assert.match(await objectives.innerText(), /≤ 200 ms[\s\S]*≤ 30 s/);
    await page.getByText("CQ5").first().waitFor();
    await noHorizontalOverflow(page, "start");
    await shot(page, shots, "start-desktop.png");

    // ---- 2. twin studio: graph inputs with evidence, 80 / 8 / 72 arithmetic, ten-replica rejection
    await page.getByRole("link", { name: "See the inputs in the twin studio" }).click();
    await page.getByTestId("scenario-name").filter({ hasText: "surge assessment" }).waitFor();
    assert.match(await page.getByTestId("budget-arithmetic").innerText(), /80 connections − 8 reserved = 72 available/);
    const why = page.getByTestId("replica-explanation");
    await why.filter({ hasText: "10 replicas: rejected." }).waitFor();
    assert.match(await why.innerText(), /10 API pods need 80 \+ 8 = 88 of 72: EXCEEDS the budget/);
    assert.match(await why.innerText(), /Bound: 8 API pods/);
    await page.getByLabel("Worker connection pools are known").uncheck();
    await why.filter({ hasText: "upper bound" }).filter({ hasText: "Bound: 9 API pods" }).waitFor();
    await page.getByLabel("Worker connection pools are known").check();
    await why.filter({ hasText: "Bound: 8 API pods" }).waitFor();
    // evidence ids open the existing claim inspector
    await page.getByRole("region", { name: "Graph inputs" }).getByRole("button", { name: /^Claim a_/ }).first().click();
    const claim = page.getByRole("dialog", { name: "Claim inspector" });
    await claim.getByRole("button", { name: "Download evidence bundle" }).waitFor();
    await page.keyboard.press("Escape");
    await claim.waitFor({ state: "detached" });
    // unsaved edits are said to be unsaved, and can be discarded without touching the scenario
    const unsaved = page.getByTestId("unsaved");
    await unsaved.getByText("No unsaved changes.").waitFor();
    await page.getByLabel("Parameter", { exact: true }).selectOption("workload.rate_scale");
    await page.getByText("Multiplies every demand segment of the scenario being forked", { exact: false }).waitFor();
    await page.locator("#ov-value").fill("1.2");
    await unsaved.getByText("a value has been typed but not added", { exact: false }).waitFor();
    await page.getByRole("button", { name: "Add override" }).click();
    await unsaved.getByText("Unsaved changes: 1 override(s) and 0 intervention(s)", { exact: false }).waitFor();
    await page.getByText("Redundancy: Editable for the database", { exact: false }).waitFor();
    // redundancy is edited like any other assumption: three members with a write quorum of two
    await page.getByLabel("Parameter", { exact: true }).selectOption("database.members");
    await page.locator("#ov-value").fill("3");
    await page.getByRole("button", { name: "Add override" }).click();
    await page.getByLabel("Parameter", { exact: true }).selectOption("database.quorum");
    await page.locator("#ov-value").fill("2");
    await page.getByRole("button", { name: "Add override" }).click();
    await unsaved.getByText("Unsaved changes: 3 override(s)", { exact: false }).waitFor();
    assert.ok((await page.locator("#iv-kind option").allTextContents()).includes("database_failover"), "failover can be added as an intervention");
    await page.getByRole("button", { name: "Discard changes" }).click();
    await unsaved.getByText("No unsaved changes.").waitFor();
    assert.equal(await page.getByLabel("Overrides to apply").count(), 0, "discard empties the form");
    // client-side range validation, then a server-validated fork
    await page.getByLabel("Parameter", { exact: true }).selectOption("cache.hit_rate");
    await page.locator("#ov-value").fill("3");
    await page.getByRole("button", { name: "Add override" }).click();
    await page.getByText("cache.hit_rate must be between 0 and 1.").waitFor();
    await page.locator("#ov-value").fill("0.6");
    await page.getByRole("button", { name: "Add override" }).click();
    await page.getByLabel("Overrides to apply").getByText("cache.hit_rate").waitFor();
    await noHorizontalOverflow(page, "twin");
    await shot(page, shots, "twin-studio-desktop.png");
    await page.getByRole("button", { name: "Create fork" }).click();
    await page.getByTestId("scenario-name").filter({ hasText: "surge assessment fork" }).waitFor();
    await page.getByRole("region", { name: "Effective overrides" }).getByText("cache.hit_rate").waitFor();

    // ---- 3. simulation lab: one short run at 5 pods with charts, summary and replay
    await goTo(page, "Simulation lab");
    await page.getByLabel("Open a scenario").selectOption({ index: 1 });
    await page.getByRole("heading", { level: 2, name: "Single run" }).waitFor();
    await page.getByLabel(/Starting ready pods/).fill("5");
    await page.getByLabel(/Quick check/).check();
    await page.getByRole("button", { name: "Start run" }).click();
    const run = page.getByTestId("run-result");
    await run.waitFor({ timeout: 60000 });
    // dependency states are reported separately; a run without a fault is available throughout and never "unknown"
    const states = page.getByTestId("dependency-states");
    await states.getByText(/Available/).first().waitFor();
    assert.match(await states.innerText(), /Unavailable\s*0 s/);
    assert.match(await states.innerText(), /not produced by the simulator/);
    assert.match(await run.innerText(), /Accept-booking objective met\s*yes \(P95 ≤ 200 ms\)/);
    assert.match(await run.innerText(), /synthetic simulation output \(not a measurement\)/);
    assert.equal(await page.getByTestId("run-charts").locator("svg[role=img]").count(), 4, "four time-series charts");
    await page.getByRole("img", { name: /Accept-booking latency P95, in ms/ }).waitFor();
    await page.getByText("objective 200 ms (dotted)").first().waitFor();
    await page.getByRole("button", { name: "Replay this run and compare digests" }).click();
    await page.getByTestId("replay").filter({ hasText: "Digests match" }).waitFor();
    // the run manifest downloads as JSON and carries what a replay needs
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download the run manifest (JSON)" }).click()]);
    assert.match(download.suggestedFilename(), /^ucio-run-manifest-x_[a-z0-9]+\.json$/);
    const manifestDoc = JSON.parse(require("node:fs").readFileSync(await download.path(), "utf8"));
    assert.ok(manifestDoc.manifest && manifestDoc.manifest.result_digest && manifestDoc.manifest.config_digest, "the manifest holds its digests");
    assert.equal(manifestDoc.kind, "run");
    // four-controller benchmark and plan-comparison table (desktop only: about 30 s of simulation)
    if (viewport.width >= 1000) {
      await page.locator("#bench-seeds").fill("1,2");
      await page.getByRole("button", { name: "Start benchmark" }).click();
      await page.getByRole("button", { name: "Compare plans" }).click();
      const bench = page.getByTestId("benchmark-result");
      await bench.waitFor({ timeout: 180000 });
      const benchText = await bench.innerText();
      for (const arm of ["fixed-peak", "reactive", "forecast", "mpc"]) assert.ok(benchText.includes(arm), `benchmark lists ${arm}`);
      assert.match(benchText, /Paired differences versus fixed-peak/);
      assert.match(benchText, /fewer than three matched seeds: no interval reported/);
      assert.match(benchText, /approximation of HPA behaviour, not Kubernetes HPA/);
      assert.match(benchText, /not a billed amount/);
      // one panel per controller, all on the same vertical scale, with the spread of the seeds as a band
      const lines = page.getByTestId("controller-timelines");
      assert.equal(await lines.locator("figure.chart").count(), 5, "five controller panels");
      const scale = (await lines.getByText(/same vertical scale \(0 to [\d.]+ ms\)/).innerText()).match(/0 to ([\d.]+) ms/)[1];
      assert.match(await lines.innerText(), /lowest to highest of 2 seeds \(shaded\)/);
      assert.match(await lines.innerText(), /not a confidence interval/);
      await page.locator("#timeline-metric").selectOption({ label: "Ready API pods" });
      await lines.getByText(/same vertical scale \(0 to [\d.]+ pods\)/).waitFor();
      assert.ok(Number(scale) > 0);
      assert.match(await lines.innerText(), /refused at admission \(queue full\)/);
      if (process.env.ACI_SHOT_DIR) await lines.screenshot({ path: require("node:path").join(process.env.ACI_SHOT_DIR, "timelines.png") });
      const plan = page.getByTestId("plan-result");
      await plan.waitFor({ timeout: 180000 });
      const planText = await plan.innerText();
      assert.match(planText, /set replicas to 8 \(rank 1\)\s*feasible/);
      assert.match(planText, /set replicas to 10\s*rejected/);
      assert.match(planText, /No-action baseline/);
      assert.match(planText, /Pareto-efficient/);
    }
    await noHorizontalOverflow(page, "lab");
    await shot(page, shots, "simulation-lab-desktop.png");

    // ---- 4. governance: advise is the default; operator switches to simulated and proposes 4 → 5
    await goTo(page, "Governance & audit");
    assert.equal(await page.getByTestId("mode").innerText(), "advise");
    await page.getByLabel("Change mode to").selectOption("simulated");
    await page.getByRole("button", { name: "Set mode" }).click();
    await page.getByText("only a human operator may change the governance mode").first().waitFor().catch(() => { throw new Error("an analyst must be refused with the server's detail"); });
    assert.equal(await page.getByTestId("mode").innerText(), "advise");
    return { page, context, problems, browser, server, claim };
  } catch (e) {
    await browser.close();
    await server.stop();
    throw e;
  }
}

async function governance(ctx, shots) {
  const { page, problems } = ctx;
  await identity(page, "demo-freight-operator");
  await page.getByLabel("Change mode to").selectOption("simulated");
  await page.getByRole("button", { name: "Set mode" }).click();
  await page.getByTestId("mode").filter({ hasText: "simulated" }).waitFor();
  // the audit trail lists the analyst's refusal and the operator's change, and its hash chain checks out
  const auditPanel = page.getByTestId("audit-trail");
  await auditPanel.getByText(/Chain intact\./).waitFor();
  const auditText = await auditPanel.innerText();
  assert.match(auditText, /refused/);
  assert.match(auditText, /does not prevent it/);
  // the newest row's hash is shown to be noted elsewhere; checking it against the trail agrees, and a wrong one does not
  const checkpoint = page.getByTestId("audit-checkpoint");
  const noted = (await checkpoint.locator("code").innerText()).trim();
  const notedRow = (await checkpoint.locator("strong").first().innerText()).trim();
  assert.match(noted, /^[0-9a-f]{64}$/);
  assert.equal(await checkpoint.getByRole("button", { name: "Check against the trail" }).isDisabled(), true);
  await checkpoint.getByLabel("Row noted earlier").fill(notedRow);
  await checkpoint.getByLabel("Its hash").fill(noted);
  await checkpoint.getByRole("button", { name: "Check against the trail" }).click();
  await checkpoint.getByText(/still has that hash/).waitFor();
  await checkpoint.getByLabel("Its hash").fill("0".repeat(64));
  await checkpoint.getByRole("button", { name: "Check against the trail" }).click();
  await checkpoint.getByText(/Not the same: the row has a different hash/).waitFor();

  // the form starts empty each time a proposal is opened, so every proposal is filled in again
  const propose = async () => {
    await page.getByLabel("Backing simulation run").selectOption({ index: 1 });
    await page.getByLabel("Set replicas to").fill("5");
    await page.getByRole("button", { name: "Create proposal" }).click();
  };
  const state = page.getByTestId("proposal-state");
  const openProposal = (id) => page.getByRole("region", { name: "Proposals" }).getByRole("link", { name: id, exact: true }).click();
  const currentId = () => new URL(page.url()).pathname.split("/").pop();

  // the automation identity (kind "agent", roles analyst + operator) may propose, but may not change the mode or approve
  await identity(page, "demo-freight-agent");
  await page.getByTestId("mode").filter({ hasText: "simulated" }).waitFor();
  await page.getByLabel("Change mode to").selectOption("advise");
  await page.getByRole("button", { name: "Set mode" }).click();
  await page.getByText("only a human operator may change the governance mode or the kill switch").first().waitFor();
  assert.equal(await page.getByTestId("mode").innerText(), "simulated");
  await propose();
  await state.filter({ hasText: "pending_approval" }).waitFor();
  await page.getByText(/Created by agent@demo-freight \(agent\)/).waitFor();
  assert.match(await page.getByTestId("proposal-model-basis").innerText(), /simulation result and not evidence about a real system: the model is uncalibrated/);
  await page.getByTestId("proposal-reasons").filter({ hasText: "an independent approval is required" }).waitFor();
  assert.match(await page.getByTestId("proposal-digest").innerText(), /^sha256:[0-9a-f]{64}$/);
  const firstId = currentId();
  assert.match(firstId, /^p_/);
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByText("only a human with role 'approver' may review").first().waitFor();
  assert.equal(await state.innerText(), "pending_approval");

  // a human operator cannot approve either: the server's 403 detail is shown
  await identity(page, "demo-freight-operator");
  await openProposal(firstId);
  await state.filter({ hasText: "pending_approval" }).waitFor();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByText("only a human with role 'approver' may review").first().waitFor();
  assert.equal(await state.innerText(), "pending_approval");

  // cancel the pending proposal: it becomes final
  await page.getByRole("button", { name: "Cancel proposal" }).click();
  await state.filter({ hasText: "canceled" }).waitFor();
  await page.getByText("This proposal is final (canceled)").waitFor();

  // kill switch on: the next proposal is denied by policy, with the reason in words
  await page.getByRole("button", { name: "Turn kill switch on" }).click();
  await page.getByTestId("kill-switch").filter({ hasText: "ON (all execution refused)" }).waitFor();
  await propose();
  await state.filter({ hasText: "denied" }).waitFor();
  await page.getByTestId("proposal-reasons").filter({ hasText: "the kill switch is engaged" }).waitFor();
  const deniedId = new URL(page.url()).pathname.split("/").pop();
  assert.notEqual(deniedId, firstId);

  // kill switch off again: a new proposal reaches pending approval
  await page.getByRole("button", { name: "Turn kill switch off" }).click();
  await page.getByTestId("kill-switch").filter({ hasText: "off" }).waitFor();
  const authorize = async () => {
    await propose();
    await state.filter({ hasText: "pending_approval" }).waitFor();
    const id = currentId();
    await identity(page, "demo-freight-approver");
    await openProposal(id);
    await state.filter({ hasText: "pending_approval" }).waitFor();
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await state.filter({ hasText: "authorized" }).waitFor();
    await identity(page, "demo-freight-operator");
    await openProposal(id);
    await state.filter({ hasText: "authorized" }).waitFor();
    return id;
  };

  // an authorized proposal has nothing to resume: the server's 409 is shown and nothing changes
  const blockedId = await authorize();
  assert.ok(![firstId, deniedId].includes(blockedId), "a third, distinct proposal");
  await page.getByRole("button", { name: "Resume" }).click();
  await page.getByText("a proposal in state 'authorized' has nothing to resume").first().waitFor();
  assert.equal(await state.innerText(), "authorized");

  // kill switch on, then execute the already authorized proposal: refused, and the proposal ends as denied
  await page.getByRole("button", { name: "Turn kill switch on" }).click();
  await page.getByTestId("kill-switch").filter({ hasText: "ON (all execution refused)" }).waitFor();
  await page.getByRole("button", { name: "Execute (simulated)" }).click();
  await state.filter({ hasText: "denied" }).waitFor();
  await page.getByTestId("proposal-reasons").filter({ hasText: "the kill switch is engaged" }).waitFor();
  await page.getByText('Execution request answered; the proposal is now "denied": the kill switch is engaged.').waitFor();
  const blocked = await page.getByTestId("decision").innerText();
  assert.ok(blocked.includes("preflight → denied"), "denied at preflight");
  assert.ok(!blocked.includes("preflight → executing"), "nothing was dispatched");
  await page.getByRole("button", { name: "Turn kill switch off" }).click();
  await page.getByTestId("kill-switch").filter({ hasText: "off" }).waitFor();

  // a fresh proposal, approved by the approver, executed by the operator
  const liveId = await authorize();
  await page.getByRole("button", { name: "Execute (simulated)" }).click();
  await state.filter({ hasText: "succeeded" }).waitFor();
  await page.getByText("Execution: carried out on the synthetic state and verified.").waitFor();
  const decision = page.getByTestId("decision");
  const timeline = await decision.getByRole("region", { name: "State transitions" }).innerText();
  for (const step of ["pending_approval → authorized", "authorized → preflight", "executing → verifying", "verifying → succeeded"]) assert.ok(timeline.includes(step), `timeline has ${step}`);
  assert.match(timeline, /approver@demo-freight/);
  assert.match(await decision.getByRole("region", { name: "Executions" }).innerText(), /4 replicas, resource version 17[\s\S]*5 replicas, resource version 18/);
  assert.match(await decision.getByRole("region", { name: "Approvals" }).innerText(), /approver@demo-freight[\s\S]*approve/);
  assert.match(await decision.innerText(), /passed/);

  // synthetic environment: the target now has 5 replicas; inject a database slowdown and see it on the target
  const target = page.getByTestId("sim-target");
  await target.filter({ hasText: "isolated synthetic copy" }).waitFor();
  assert.equal(await page.getByTestId("target-fault").innerText(), "none");
  await page.getByRole("button", { name: "Inject database slowdown (synthetic)" }).click();
  await page.getByTestId("target-fault").filter({ hasText: "database_slowdown" }).waitFor();
  assert.match(await page.getByTestId("target-fault").innerText(), /factor: 4/);
  await noHorizontalOverflow(page, "governance");
  await shot(page, shots, "governance-desktop.png");

  // CQ16 on the denied decision: why it was denied and which policy version applied
  await goTo(page, "Questions");
  await page.getByRole("button", { name: /^CQ16 / }).click();
  await page.getByLabel("Decision (proposal)").selectOption(deniedId);
  await page.getByRole("button", { name: "Run this question" }).click();
  const cq16 = page.getByTestId("question-answer");
  await cq16.waitFor();
  assert.match(await cq16.innerText(), /the kill switch is engaged/);
  assert.match(await cq16.innerText(), /policy version\s*demo-v1/);
  await noHorizontalOverflow(page, "CQ16");

  // CQ17 on the executed decision: every reproduction check holds (desktop only)
  if (shots) {
    await page.getByRole("button", { name: /^CQ17 / }).click();
    await page.getByRole("heading", { level: 2, name: "CQ17", exact: true }).waitFor();
    await page.getByLabel("Decision (proposal)").selectOption(liveId);
    await page.getByRole("button", { name: "Run this question" }).click();
    const cq17 = page.getByTestId("question-answer").filter({ hasText: "Answer to CQ17" });
    await cq17.waitFor({ timeout: 60000 });
    const cq17Text = await cq17.innerText();
    assert.match(cq17Text, /state\s*succeeded/);
    assert.match(cq17Text, /reproducible\s*yes/);
    for (const check of ["plan digest matches", "simulation replay matches", "authorization recorded", "verification recorded"]) assert.match(cq17Text, new RegExp(`${check}\\s*yes`), `CQ17 check ${check}`);
    assert.match(await page.getByTestId("time-scope").innerText(), /valid at\s*2026-01-01 10:40 UTC/);
    await noHorizontalOverflow(page, "CQ17");
  }

  assert.deepEqual(problems, [], "no console errors or failed requests other than the deliberate refusals");
}

async function full(viewport, shots) {
  const ctx = await walkthrough(viewport, shots);
  try {
    await governance(ctx, shots);
  } finally {
    await ctx.browser.close();
    await ctx.server.stop();
  }
}

test("phase 2 walkthrough at desktop width (1280x800)", { timeout: 300000 }, async () => {
  await full({ width: 1280, height: 800 }, true);
});

test("phase 2 walkthrough at narrow width (390x844)", { timeout: 300000 }, async () => {
  await full({ width: 390, height: 844 }, false);
});
