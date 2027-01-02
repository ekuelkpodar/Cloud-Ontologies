// Enterprise views: security posture and incidents & drift, as the analyst (refused where the role lacks the
// permission) and as the operator. One fresh server per viewport; nothing outside it is contacted.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { startServer } = require("./helper.cjs");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

async function goTo(page, name) {
  const toggle = page.getByRole("button", { name: "Menu" });
  if (await toggle.isVisible()) await toggle.click();
  await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name, exact: true }).click();
}

async function noHorizontalOverflow(page, where) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(overflow <= 1, `${where}: page scrolls horizontally by ${overflow}px`);
}

async function walkthrough(viewport) {
  const server = await startServer();
  const browser = await chromium.launch();
  try {
    const page = await (await browser.newContext({ viewport })).newPage();
    page.setDefaultTimeout(20000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    const refused = [];
    page.on("response", (r) => { if (r.status() === 403) refused.push(r.url()); });
    await page.goto(server.baseURL + "/");

    // ---- the analyst may not read posture: the refusal is shown, not an empty table
    await goTo(page, "Security posture");
    await page.getByRole("heading", { level: 1, name: "Security posture" }).waitFor();
    await page.getByText("This identity may not read posture answers or findings").waitFor();
    assert.equal(await page.getByTestId("posture-results").count(), 0, "no results are shown to a role without the permission");
    assert.deepEqual(refused, [], "the page asks for nothing the role would be refused");
    await goTo(page, "Incidents & drift");
    await page.getByText("This identity may not read structural findings").waitFor();
    assert.equal(await page.getByRole("button", { name: "Compare and record findings" }).isDisabled(), true);
    await page.getByTestId("runbooks").waitFor();                      // the catalog itself is readable by an analyst
    assert.deepEqual(refused, [], "the page asks for nothing the role would be refused");
    await goTo(page, "Security posture");

    // ---- the operator sees answers, with unknown kept apart from pass and no compliance claim
    await page.getByLabel("Demo identity").selectOption("demo-freight-operator");
    const summary = page.getByTestId("posture-summary");
    await summary.waitFor();
    const summaryText = await summary.innerText();
    assert.match(summaryText, /7 fail/);
    assert.match(summaryText, /24 unknown/);
    assert.match(summaryText, /13 pass/);
    assert.match(summaryText, /Not a compliance statement/);
    assert.match(summaryText, /the fact the rule needs is not recorded/);
    const results = await page.getByTestId("posture-results").innerText();
    assert.match(results, /database\.multi-zone/);
    assert.match(results, /authorizes nothing/);
    assert.match(await page.getByTestId("posture-gaps").innerText(), /access_denied/);
    await page.getByText("No finding has been imported for this tenant.").waitFor();
    // ---- an exception: the failure stays a failure and is shown as accepted, with its owner and end
    const exceptionForm = page.getByTestId("posture-exception-form");
    assert.ok(await exceptionForm.getByRole("button", { name: "Record exception" }).isDisabled(), "an exception needs a failure, an owner and a justification");
    await exceptionForm.getByLabel("Failure to accept", { exact: true }).selectOption({ label: "database.multi-zone on orders-db" });
    await exceptionForm.getByLabel("Exception owner", { exact: true }).fill("data-platform");
    await exceptionForm.getByLabel("Exception justification", { exact: true }).fill("single-zone until the migration window");
    await exceptionForm.getByRole("button", { name: "Record exception" }).click();
    await page.getByText(/Exception recorded until .* The answer is still a failure/).waitFor();
    await page.getByTestId("posture-results").getByText(/owner data-platform/).waitFor();
    assert.match(await page.getByTestId("posture-summary").innerText(), /7\s*fail/, "an accepted failure is still counted as a failure");
    await noHorizontalOverflow(page, "posture");

    // ---- kept evaluations: nothing to compare with at first; a second keep of the same answers makes no new record
    const history = page.getByTestId("posture-history");
    await history.getByText("No evaluation has been kept, so there is no earlier one to compare with.").waitFor();
    await history.getByRole("button", { name: "Keep this evaluation" }).click();
    await history.getByText(/Kept \d+ answers as they are now\./).waitFor();
    await history.getByText("Kept evaluations (1), newest first").waitFor();
    assert.match(await history.innerText(), /not compared: this is the first recorded evaluation/);
    assert.match(await history.innerText(), /not a compliance statement/);
    await history.getByRole("button", { name: "Keep this evaluation" }).click();
    await history.getByText(/already kept; no new record was made|Kept \d+ answers as they are now\./).waitFor();

    // ---- incidents & drift: empty states first, then a comparison records findings
    await goTo(page, "Incidents & drift");
    await page.getByText("No structural finding is recorded.").waitFor();
    await page.getByText("No incident has been reported for this tenant.").waitFor();
    const runbooks = page.getByTestId("runbooks");
    await runbooks.waitFor();
    const runbookText = await runbooks.innerText();
    assert.match(runbookText, /Change replicas inside the pre-approved bounds/);
    assert.match(runbookText, /governed proposal flow \(simulated\)/);
    assert.match(runbookText, /secret access or rotation/);
    assert.equal((runbookText.match(/none: described for a person/g) || []).length, 4, "four runbooks have no execution path");
    const scanRequest = page.waitForRequest((r) => r.url().includes("/v1/findings/structural/scans") && r.method() === "POST");
    await page.getByRole("button", { name: "Compare and record findings" }).click();
    const sentHistory = (await scanRequest).postDataJSON().history_valid_at;
    assert.ok(Array.isArray(sentHistory) && sentHistory.length >= 1 && sentHistory.length <= 8, "earlier recorded times are sent as history");
    assert.deepEqual([...sentHistory].sort(), sentHistory, "oldest first");
    await page.getByText(/earlier recorded times? as history/).first().waitFor();
    const findings = page.getByTestId("structural-findings");
    await findings.waitFor();
    assert.match(await findings.innerText(), /ownership_change/);
    await page.getByText(/Compared the graph at .* finding/).waitFor();
    await noHorizontalOverflow(page, "incidents");

    // ---- triage: acknowledging is recorded and can be undone
    await page.getByRole("button", { name: "Acknowledge the ownership_change finding" }).click();
    await page.getByText("Finding acknowledged.").waitFor();
    await page.getByRole("button", { name: "Reopen the ownership_change finding" }).waitFor();
    assert.match(await findings.innerText(), /acknowledged/);
    await page.getByRole("button", { name: "Reopen the ownership_change finding" }).click();
    await page.getByText("Finding reopened.").waitFor();
    assert.ok(await page.getByRole("button", { name: "Dismiss the ownership_change finding" }).isDisabled(), "a finding cannot be dismissed without a reason");
    await page.getByLabel("Reason for dismissing", { exact: true }).fill("planned team reorganisation");
    await page.getByRole("button", { name: "Dismiss the ownership_change finding" }).click();
    await page.getByText(/Finding dismissed\. .* not a statement that the change was safe/).waitFor();
    assert.match(await findings.innerText(), /dismissed/);

    // ---- a rating is an opinion kept with the finding; the summary says how little two ratings show
    const feedback = page.getByTestId("finding-feedback");
    assert.match(await feedback.innerText(), /not a measured precision/);
    await page.getByTestId("structural-findings").getByRole("button", { name: /^Rate the .* finding useful$/ }).first().click();
    await page.getByText(/Recorded that the finding was useful\. A rating is an opinion/).waitFor();
    await feedback.getByText(/100% \(95% interval \d+% to 100%\)/).waitFor();
    assert.match(await feedback.innerText(), /too few to read: fewer than 20 rated/);
    await page.getByTestId("structural-findings").getByText(/rated useful/).first().waitFor();

    // ---- a suppression: needs a reason, has an end, and the findings stay listed, marked
    const suppressions = page.getByTestId("suppressions");
    await suppressions.getByText("No suppression is recorded.").waitFor();
    assert.ok(await suppressions.getByRole("button", { name: "Suppress this kind" }).isDisabled(), "a suppression needs a reason");
    await suppressions.getByLabel("Kind to suppress").selectOption("ownership_change");
    await suppressions.getByLabel("Suppression reason").fill("team reorganisation this week");
    await suppressions.getByRole("button", { name: "Suppress this kind" }).click();
    await suppressions.getByText(/Findings of kind ownership_change are marked suppressed until .* still recorded and still listed here/).waitFor();
    await suppressions.getByText("Recorded suppressions (1)").waitFor();
    await page.getByTestId("structural-findings").getByText(/\(suppressed\)/).first().waitFor();
    assert.match(await suppressions.innerText(), /not a statement that the changes are safe/);
    // one subject only: the choice is among the subjects of findings of that kind, shown by name
    await suppressions.getByLabel("Kind to suppress").selectOption("ownership_change");
    const subjectChoice = suppressions.getByLabel("Subject to suppress");
    const subjectLabels = await subjectChoice.locator("option").allInnerTexts();
    assert.equal(subjectLabels[0], "every subject");
    assert.ok(subjectLabels.length > 1 && !/^r_/.test(subjectLabels[1]), "a subject is shown by its name, not its id: " + subjectLabels[1]);
    await subjectChoice.selectOption({ index: 1 });
    await suppressions.getByLabel("Suppression reason").fill("this one moved teams");
    await suppressions.getByRole("button", { name: "Suppress for this subject" }).click();
    await suppressions.getByText(/Findings of kind ownership_change about .+ are marked suppressed until/).waitFor();
    await suppressions.getByText("Recorded suppressions (2)").waitFor();
    assert.ok((await suppressions.innerText()).includes(subjectLabels[1]), "the list names the subject");

    // ---- failure scenarios: a calculation on a model, with what it means and how the model was derived
    await goTo(page, "Failure scenarios");
    await page.getByText("No scenario has been calculated yet.").waitFor();
    await page.getByLabel("Resource that stops").selectOption({ label: "DatabaseInstance: orders-db" });
    await page.getByRole("button", { name: "Run scenario" }).click();
    const scenario = page.getByTestId("scenario-summary");
    await scenario.waitFor();
    const scenarioText = await scenario.innerText();
    assert.match(scenarioText, /If orders-db stopped for 10 minutes/);
    assert.match(scenarioText, /5 other resources would stop or degrade/);
    assert.match(scenarioText, /not a forecast/);
    const affected = await page.getByTestId("scenario-affected").innerText();
    assert.match(affected, /Booking API/);
    assert.match(affected, /orders-db → Booking API/);
    assert.match(await page.getByTestId("scenario-ranking").innerText(), /not thereby safe/);
    // keeping the scenario stores it once for this graph
    const keptScenarios = page.getByTestId("kept-scenarios");
    await page.getByRole("button", { name: "Run and keep the result" }).click();
    await page.getByText(/Kept with the scenario as run|already kept on/).first().waitFor();
    await keptScenarios.getByText("orders-db").first().waitFor();
    const keptRows = await keptScenarios.locator("tbody tr").count();
    await page.getByRole("button", { name: "Run and keep the result" }).click();
    await page.getByText(/This scenario on this graph was already kept on .* nothing new was stored/).waitFor();
    assert.equal(await keptScenarios.locator("tbody tr").count(), keptRows);
    // a model the user writes: the example is labelled as made up; the answer names its own nodes and keeps nothing
    const own = page.getByTestId("own-model");
    assert.match(await own.innerText(), /made up and are not this tenant's/);
    await own.getByRole("button", { name: "Run on this model", exact: true }).click();
    const ownResult = page.getByTestId("own-model-result");
    await ownResult.waitFor();
    assert.match(await ownResult.innerText(), /2 other resources would stop or degrade in the model you supplied \(4 nodes, 3 dependencies\)\. Nothing was kept\./);
    assert.match(await ownResult.innerText(), /db → api → web/);
    assert.equal(await keptScenarios.locator("tbody tr").count(), keptRows, "a supplied model is not kept unless asked");
    // the example compares one change to the model; whether it can be made is not considered
    assert.match(await ownResult.innerText(), /type: remove_dependency, from: api, to: db/);
    assert.match(await ownResult.innerText(), /Whether it can be made, what it costs and who approves it are not considered/);
    await own.getByRole("button", { name: "Run on this model and keep the result" }).click();
    await own.getByText(/Kept with the model and scenario as written|already kept on/).waitFor();
    await keptScenarios.getByText(/supplied \(4 nodes\)/).first().waitFor();
    assert.equal(await keptScenarios.locator("tbody tr").count(), keptRows + 1);
    await own.getByLabel("Model and scenario (cascade-model/1, JSON)").fill("{ not json");
    await own.getByRole("button", { name: "Run on this model", exact: true }).click();
    await own.getByText(/This is not valid JSON/).waitFor();
    await own.getByLabel("Model and scenario (cascade-model/1, JSON)").fill(JSON.stringify({ model: { schema: "other" }, scenario: { shocks: [] } }));
    await own.getByRole("button", { name: "Run on this model", exact: true }).click();
    await own.getByText(/The model or scenario was refused/).waitFor();
    assert.equal(await page.getByTestId("own-model-result").count(), 0, "a refused model leaves no earlier answer on screen");
    await page.getByText(/How the model was derived from the graph/).click();
    await page.getByText("dependsOn: a hard, declared dependency").waitFor();
    await noHorizontalOverflow(page, "failure scenarios");
    await goTo(page, "Incidents & drift");

    // ---- planning studio: the example is labelled as made up; a plan, then an abstention when a constraint cannot be met
    await goTo(page, "Planning studio");
    await page.getByText(/Its figures are made up and are not this tenant's capacities/).waitFor();
    await page.getByRole("button", { name: "Plan", exact: true }).click();
    const recommended = page.getByTestId("plan-recommended");
    await recommended.waitFor();
    const recommendedText = await recommended.innerText();
    assert.match(recommendedText, /api\.replicas = 9, db\.tier = l at 2\.10 per hour/);
    // with a resource named, the same plan also lists what is recorded about it
    assert.equal(await page.getByTestId("plan-context").count(), 0);
    await page.getByLabel("Resource this plan concerns (optional)").selectOption({ label: "DatabaseInstance: orders-db" });
    await page.getByRole("button", { name: "Plan", exact: true }).click();
    const planContext = page.getByTestId("plan-context");
    await planContext.waitFor();
    assert.match(await planContext.innerText(), /database\.replica-elsewhere \(medium\)/);
    assert.match(await planContext.innerText(), /changed no figure and no constraint of this plan/);
    assert.match(await page.getByTestId("plan-recommended").innerText(), /api\.replicas = 9, db\.tier = l at 2\.10 per hour/);
    await page.getByLabel("Resource this plan concerns (optional)").selectOption("");
    assert.match(recommendedText, /exact/);
    const steps = await page.getByTestId("plan-steps").innerText();
    assert.match(steps, /db\.tier: m → l/);
    assert.match(steps, /needs approval/);
    assert.match(steps, /Nothing here is a proposal/);
    // keeping the answer stores it once; keeping the same problem again stores nothing new
    const keptPlans = page.getByTestId("kept-plans");
    await keptPlans.getByText("No plan has been kept for this tenant.").waitFor();
    await page.getByRole("button", { name: "Plan and keep the answer" }).click();
    await page.getByText("Kept with its problem. A kept plan is advice that was given, not a proposal.").waitFor();
    await keptPlans.getByText("2.40", { exact: true }).waitFor();          // the recommended allocation's cost, not the cheapest feasible one
    await page.getByRole("button", { name: "Plan and keep the answer" }).click();
    await page.getByText(/This problem was already kept on .* nothing new was stored/).waitFor();
    assert.equal(await keptPlans.locator("tbody tr").count(), 1);
    const box = page.getByLabel(/Problem/);
    await box.fill((await box.inputValue()).replace('"coef": 40', '"coef": 60'));
    await page.getByRole("button", { name: "Plan", exact: true }).click();
    const abstention = page.getByTestId("plan-abstention");
    await abstention.waitFor();
    assert.match(await abstention.innerText(), /No plan: no feasible plan/);
    assert.match(await abstention.innerText(), /No constraint was relaxed/);
    await box.fill("{not json");
    await page.getByRole("button", { name: "Plan", exact: true }).click();
    await page.getByText("The problem is not valid JSON. Nothing was sent.").waitFor();
    await noHorizontalOverflow(page, "planning studio");

    // ---- benchmarks: the recorded report, with no target shown as met
    await goTo(page, "Benchmarks");
    const benchSummary = page.getByTestId("benchmark-summary");
    await benchSummary.waitFor();
    const benchText = await benchSummary.innerText();
    assert.match(benchText, /9: 0 passed, 9 NOT EVALUATED/);
    assert.match(benchText, /production 0/);
    assert.match(benchText, /Every measured value here is synthetic/);
    await page.getByLabel("Show results").selectOption("targets");
    const targetRows = await page.getByTestId("benchmark-results").innerText();
    assert.match(targetRows, /Results \(9 of 96\)/);
    assert.ok(!/\bpass(ed)?\b/i.test(targetRows.replace(/never scored against a target/, "")), "no target row claims a pass");
    assert.match(targetRows, /NOT EVALUATED/);
    await noHorizontalOverflow(page, "benchmarks");

    // ---- graph structure: computed from the recorded graph, with names, and said not to be a risk score
    await goTo(page, "Graph structure");
    const structure = page.getByTestId("structure-summary");
    await structure.waitFor();
    const structureText = await structure.innerText();
    assert.match(structureText, /113 resources, 164 recorded relationships/);
    assert.match(structureText, /Separate pieces\s*9/);
    assert.match(await page.getByTestId("structure-ranking").innerText(), /Booking API/);
    assert.match(await page.getByTestId("structure-cut").innerText(), /found by a heuristic; a thinner split may exist/);
    const communitiesText = await page.getByTestId("structure-communities").innerText();
    assert.match(communitiesText, /\d+ groups, \d+ of them a single resource/);
    assert.match(communitiesText, /Louvain/);
    assert.match(communitiesText, /not a team/);
    const redundancyText = await page.getByTestId("structure-redundancy").innerText();
    assert.match(redundancyText, /Recorded sets of copies \(5\)/);
    assert.match(redundancyText, /all copies in /);
    assert.match(redundancyText, /not thereby resilient/);
    const domainsText = await page.getByTestId("structure-domains").innerText();
    assert.match(domainsText, /Recorded failure domains \(4\)/);
    assert.match(domainsText, /88 resources have no recorded placement\. They are not known to be outside these domains\./);
    assert.match(domainsText, /Not a prediction of what fails when a domain is lost/);
    await page.getByText(/none of them is a measurement of a system, a risk score or a prediction/).waitFor();
    await noHorizontalOverflow(page, "graph structure");

    // ---- ingestion and calibration: an empty queue is not presented as complete data, and no model is presented as calibrated
    await goTo(page, "Ingestion & calibration");
    const queue = page.getByTestId("ingest-health");
    await queue.waitFor();
    const queueText = await queue.innerText();
    assert.match(queueText, /Accepting events\s*yes/);
    assert.match(queueText, /does not say that any source is sending/);
    await page.getByText(/No twin model has been calibrated for this tenant\. Every prediction .* is uncalibrated/).waitFor();
    // ---- a calibration run from a file: a generated dataset is recorded as generated, and a bad file is not sent
    const calibration = page.getByTestId("calibration-form");
    assert.ok(await calibration.getByRole("button", { name: "Fit and record" }).isDisabled(), "nothing to fit without a file");
    const bad = path.join(server.dataDir, "bad.json");
    fs.writeFileSync(bad, "{not json");
    await calibration.getByLabel("Observations file").setInputFiles(bad);
    await calibration.getByRole("button", { name: "Fit and record" }).click();
    await calibration.getByText("The file is not JSON. Nothing was sent.").waitFor();
    const observations = path.join(server.dataDir, "observations.json");
    execFileSync(server.python, ["-c", [
      "import json, sys",
      "from aci.twin import calibrate",
      "from aci.twin.config import apply_overrides, reference_config",
      "truth = apply_overrides(reference_config(), {'api.cpu_ms': 38, 'database.write_ms': 55})",
      "json.dump(calibrate.generate_observations(truth, seed=1), open(sys.argv[1], 'w'))",
    ].join("\n"), observations]);
    await calibration.getByLabel("Observations file").setInputFiles(observations);
    await calibration.getByRole("button", { name: "Fit and record" }).click();
    await calibration.getByText(/Recorded model \S+: \w+, fitted to generated data, not measurements\./).waitFor({ timeout: 60000 });
    const models = page.getByTestId("twin-models");
    await models.waitFor();
    assert.match(await models.innerText(), /generated data \(not measurements\)/);
    assert.match(await models.innerText(), /cannot support a change outside simulation/);
    await noHorizontalOverflow(page, "ingestion and calibration");
    await goTo(page, "Incidents & drift");

    // ---- an incident: typed symptoms only; a stated symptom with no record behind it leads to an abstention
    const form = page.getByTestId("incident-form");
    assert.ok(await form.getByRole("button", { name: "Record and get advice" }).isDisabled(), "nothing can be recorded before a service and a symptom are chosen");
    await form.getByLabel("Service").selectOption({ label: "Booking API" });
    await form.getByLabel("saturation").check();
    await form.getByRole("button", { name: "Record and get advice" }).click();
    const advice = page.getByTestId("incident-advice");
    await advice.waitFor();
    const adviceText = await advice.innerText();
    assert.match(adviceText, /abstain/);
    assert.match(adviceText, /only the stated symptom/);
    assert.match(adviceText, /No runbook is recommended/);
    await page.getByTestId("incidents").getByText("abstain").waitFor();
    await noHorizontalOverflow(page, "incident advice");

    // ---- another tenant sees none of it
    await page.getByLabel("Demo identity").selectOption("demo-rival-operator");
    await page.getByText("No structural finding is recorded.").waitFor();
    await page.getByText("No incident has been reported for this tenant.").waitFor();
    assert.equal(await page.getByTestId("incident-advice").count(), 0);
    assert.equal(await page.getByTestId("structural-findings").count(), 0);
    assert.deepEqual(errors, [], "no uncaught page errors");
  } finally {
    await browser.close();
    await server.stop();
  }
}

test("enterprise views at desktop width (1280x800)", { timeout: 300000 }, async () => {
  await walkthrough({ width: 1280, height: 800 });
});

test("enterprise views at narrow width (390x844)", { timeout: 300000 }, async () => {
  await walkthrough({ width: 390, height: 844 });
});
