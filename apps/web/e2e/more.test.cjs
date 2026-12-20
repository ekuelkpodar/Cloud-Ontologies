// Phase-3 walkthrough: integrations, competency questions, forecast evaluation, the experiment
// list refreshing itself, and the offline API reference. One fresh server per viewport.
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

async function runQuestion(page, n) {
  await page.getByRole("button", { name: new RegExp(`^CQ${n} `) }).click();
  await page.getByRole("heading", { level: 2, name: `CQ${n}`, exact: true }).waitFor();
  return page.getByTestId("question-answer");
}

async function walkthrough(viewport, shots) {
  const desktop = viewport.width >= 1000;
  const server = await startServer();
  const browser = await chromium.launch();
  fs.mkdirSync(SCREENSHOTS, { recursive: true });
  try {
    const context = await browser.newContext({ viewport, deviceScaleFactor: 2 });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    const problems = watchPage(page); // nothing is allowed to fail in this walkthrough
    await page.goto(server.baseURL + "/");

    // ---- 1. integrations: capability matrix with the status in words
    await goTo(page, "Integrations");
    const matrix = page.getByTestId("integrations");
    await matrix.waitFor();
    const matrixText = await matrix.innerText();
    for (const expected of ["Local policy engine", "Open Policy Agent", "AEGIS-T2A", "tested locally", "fixture-tested", "implemented but unverified"]) assert.ok(matrixText.includes(expected), `matrix shows ${expected}`);
    assert.match(matrixText, /cannot bind a decision to a plan digest/, "a blocker is shown as text");
    for (const label of ["tested locally", "fixture-tested", "implemented but unverified", "blocked", "planned"]) await page.getByRole("listitem").filter({ hasText: label }).first().waitFor();
    await noHorizontalOverflow(page, "integrations");
    await shot(page, shots, "integrations-desktop.png");

    // ---- 2. competency questions
    await goTo(page, "Questions");
    await page.getByRole("heading", { level: 2, name: "All questions (18)" }).waitFor();
    assert.equal(await page.locator(".question-list button").count(), 18);

    let answer = await runQuestion(page, 2);
    await page.getByText("Not run yet in this view.").waitFor();
    await page.getByRole("button", { name: "Run this question" }).click();
    await answer.waitFor();
    let textValue = await answer.innerText();
    assert.match(textValue, /team-booking-core/);
    assert.match(textValue, /Accept freight bookings/);
    assert.match(textValue, /valid at \(UTC\)/);
    assert.match(textValue, /Evidence \(\d+ claims?\)/);
    assert.match(textValue, /Declared catalog evidence/);
    assert.match(textValue, /ask with an earlier known_at/);
    // an evidence id opens the existing claim inspector
    await answer.getByRole("button", { name: /^Claim a_/ }).first().click();
    const drawer = page.getByRole("dialog", { name: "Claim inspector" });
    await drawer.waitFor();
    await page.keyboard.press("Escape");
    await drawer.waitFor({ state: "detached" });

    answer = await runQuestion(page, 5);
    await page.getByRole("button", { name: "Run this question" }).click();
    await answer.waitFor();
    textValue = await answer.innerText();
    assert.match(textValue, /rate-cache/);
    assert.match(textValue, /orders-db/);
    assert.match(textValue, /Degraded/);

    answer = await runQuestion(page, 18);
    await page.getByRole("button", { name: "Run this question" }).click();
    const isolation = page.getByTestId("isolation");
    await isolation.waitFor();
    assert.match(await isolation.innerText(), /No: the probing tenant could not infer any resource of the other tenant/);
    const probeRows = isolation.getByRole("table").locator("tbody tr");
    assert.ok((await probeRows.count()) >= 8, "one row per probe");
    for (const probe of ["search", "counts", "traversal", "exports", "errors", "events", "scenario reports"]) assert.ok((await isolation.innerText()).includes(probe), `probe ${probe}`);
    assert.equal(await isolation.getByText("0 (none)").count(), await probeRows.count(), "every probe reports zero leaks");
    assert.match(await answer.innerText(), /Timing side channels are not measured/);
    await noHorizontalOverflow(page, "questions CQ18");
    await shot(page, shots, "questions-desktop.png");

    if (desktop) {
      answer = await runQuestion(page, 14);
      await page.getByLabel(/Burst rate/).fill("5000");
      assert.ok(await page.getByRole("button", { name: "Run this question" }).isDisabled(), "out-of-range burst is refused client-side");
      await page.getByLabel(/Burst rate/).fill("120");
      await page.getByLabel(/Burst duration/).fill("60");
      await page.getByRole("button", { name: "Run this question" }).click();
      await answer.waitFor({ timeout: 60000 });
      textValue = await answer.innerText();
      assert.match(textValue, /synthetic simulation output \(not a measurement\)/);
      assert.match(textValue, /burst rps\s*120/);
      assert.match(textValue, /p95 ms/);
      assert.match(textValue, /uncalibrated synthetic model/);
      await noHorizontalOverflow(page, "questions CQ14");
      await shot(page, shots, "questions-cq14-desktop.png");
    }

    // ---- 3. forecast evaluation (in the simulation lab)
    await goTo(page, "Simulation lab");
    const evaluation = page.getByTestId("forecast-evaluation");
    await evaluation.getByTestId("forecast-horizon").first().waitFor();
    assert.equal(await evaluation.getByTestId("forecast-horizon").count(), 3);
    textValue = await evaluation.innerText();
    for (const expected of ["Horizon 5 min", "Horizon 15 min", "Horizon 60 min", "last-value", "seasonal-naive", "moving-average", "Test WAPE", "Test bias (requests/s)", "Interval coverage on test"]) assert.ok(textValue.includes(expected), `evaluation shows ${expected}`);
    assert.match(textValue, /repeats the same hourly surge/);
    assert.match(textValue, /Selected baseline: seasonal-naive/);
    assert.match(await evaluation.getByTestId("tree-model").innerText(), /not trained[\s\S]*at least 8 are required/);
    await noHorizontalOverflow(page, "forecast evaluation");
    await shot(page, shots, "forecast-evaluation-desktop.png");

    // ---- 4. the experiment list re-reads itself when a job finishes
    await page.getByRole("button", { name: "Create baseline from a new snapshot" }).click();
    await page.getByRole("heading", { level: 2, name: "Single run" }).waitFor();
    const experiments = page.getByRole("region", { name: "Experiments" });
    await page.getByText("No experiment has been submitted yet.").waitFor();
    await page.getByLabel(/Quick check/).check();
    await page.getByRole("button", { name: "Start run" }).click();
    await page.getByTestId("run-result").waitFor({ timeout: 60000 });
    await experiments.getByRole("row").filter({ hasText: "succeeded" }).first().waitFor(); // no click on "Refresh now"
    assert.match(await experiments.innerText(), /x_[a-z0-9]+/);

    // ---- CQ15 needs a scenario and runs for about half a minute (desktop only)
    if (desktop) {
      await goTo(page, "Questions");
      answer = await runQuestion(page, 15);
      await page.getByLabel("Scenario", { exact: true }).selectOption({ index: 1 });
      await page.getByRole("button", { name: "Run this question" }).click();
      await page.getByText(/Waiting for the server… \d+ s elapsed \(no progress is reported/).waitFor();
      await answer.waitFor({ timeout: 150000 });
      assert.match(await answer.innerText(), /synthetic simulation output \(not a measurement\)/);
      await noHorizontalOverflow(page, "questions CQ15");
    }

    // ---- 5. the API reference is linked and served by this build
    const docs = page.getByRole("link", { name: "API reference" });
    assert.equal(await docs.getAttribute("href"), "/v1/docs");
    const response = await page.request.get(server.baseURL + "/v1/docs");
    assert.equal(response.status(), 200);
    assert.ok(!/<script[^>]+src=["']https?:/i.test(await response.text()), "the reference page loads no external script");

    assert.deepEqual(problems, [], "no console errors and no failed requests");
  } finally {
    await browser.close();
    await server.stop();
  }
}

test("phase 3 walkthrough at desktop width (1280x800)", { timeout: 400000 }, async () => {
  await walkthrough({ width: 1280, height: 800 }, true);
});

test("phase 3 walkthrough at narrow width (390x844)", { timeout: 300000 }, async () => {
  await walkthrough({ width: 390, height: 844 }, false);
});
