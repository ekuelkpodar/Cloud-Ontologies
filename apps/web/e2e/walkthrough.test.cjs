// M3 walkthrough in a real browser, at a desktop and a phone width, against the real API
// (synthetic fixtures, fixed demo clock). Run with `npm run e2e` after `npm run build`.
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { startServer, watchPage, SCREENSHOTS } = require("./helper.cjs");

let server;
let browser;

before(async () => {
  server = await startServer();
  browser = await chromium.launch();
  fs.mkdirSync(SCREENSHOTS, { recursive: true });
});

after(async () => {
  if (browser) await browser.close();
  if (server) await server.stop();
});

async function goTo(page, name) {
  const toggle = page.getByRole("button", { name: "Menu" });
  if (await toggle.isVisible()) await toggle.click();
  await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name, exact: true }).click();
}

async function noHorizontalOverflow(page, where) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(overflow <= 1, `${where}: page scrolls horizontally by ${overflow}px`);
}

async function walkthrough(viewport, shots) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 2, acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const problems = watchPage(page);
  try {
    // 1. open the app
    await page.goto(server.baseURL + "/");
    await page.getByRole("heading", { level: 1, name: "Can we absorb the next booking surge?" }).waitFor();
    await page.getByText("fixed demo clock (not live)").first().waitFor();
    await page.locator(".identity-who").filter({ hasText: "tenant demo-freight" }).waitFor();
    await page.getByRole("button", { name: "Assess the surge" }).waitFor();
    await page.getByText("CQ5").first().waitFor();
    await page.getByText("stale series cache.hit_ratio").first().waitFor();
    await noHorizontalOverflow(page, "start");

    // 2. explorer finds the Booking API; the detail drawer opens and closes with Esc
    await goTo(page, "Cloud explorer");
    await page.getByLabel("Text (label or native kind)").fill("Booking");
    await page.getByLabel("Type", { exact: true }).selectOption("Microservice");
    const resources = page.getByRole("region", { name: "Resources" });
    await resources.getByRole("button", { name: "Booking API", exact: true }).waitFor();
    await page.getByText("1 resource(s) match the filters").first().waitFor();
    assert.match(await resources.innerText(), /Microservice/);
    await resources.getByRole("button", { name: "Booking API", exact: true }).click();
    const resourceDrawer = page.getByRole("dialog", { name: "Resource details" });
    await resourceDrawer.getByRole("heading", { name: "Booking API" }).waitFor();
    await resourceDrawer.getByText("withheld (kept in authorized storage only)").first().waitFor();
    await resourceDrawer.getByTestId("freshness").getByText("last reported", { exact: false }).first().waitFor();
    await page.keyboard.press("Escape");
    await resourceDrawer.waitFor({ state: "detached" });
    // the scope filter narrows the inventory to one account, project, cluster or namespace
    await page.getByLabel("Text (label or native kind)").fill("");
    await page.getByLabel("Type", { exact: true }).selectOption("");
    const scopeSelect = page.getByLabel("Scope (account, project, cluster, namespace…)");
    assert.ok((await scopeSelect.locator("option").count()) > 2, "several scopes are offered");
    const total = async () => Number((await page.locator("body").innerText()).match(/(\d+) resource\(s\)/)[1]);
    await page.waitForFunction(() => /\d+ resource\(s\) ·/.test(document.body.innerText));   // no filter is active
    const unfiltered = await total();
    await scopeSelect.selectOption({ index: 1 });
    // the heading switches to "match the filters" at once; the count follows when the filtered page has loaded
    await page.waitForFunction((n) => { const m = document.body.innerText.match(/(\d+) resource\(s\) match the filters/); return m !== null && Number(m[1]) < n; }, unfiltered);
    const narrowed = await total();
    assert.ok(narrowed > 0 && narrowed < unfiltered, `scope filter narrows ${unfiltered} to ${narrowed}`);
    await scopeSelect.selectOption("");
    await noHorizontalOverflow(page, "explorer");

    // 3. dependency map: three declared dependencies in the table alternative
    await goTo(page, "Dependency map");
    await page.getByRole("heading", { level: 2, name: /Booking API/ }).waitFor();
    const declared = page.getByRole("region", { name: "Declared dependencies" });
    await declared.waitFor();
    const rows = declared.locator("tbody tr");
    assert.equal(await rows.count(), 3, "three declared dependencies");
    const declaredText = await declared.innerText();
    for (const name of ["orders-db", "rate-cache", "confirmations"]) assert.ok(declaredText.includes(name), `declared dependency ${name}`);
    assert.match(await rows.filter({ hasText: "rate-cache" }).first().innerText(), /soft[\s\S]*orders-db/, "rate-cache is soft with fallback orders-db");
    assert.match(await rows.filter({ hasText: "confirmations" }).innerText(), /hard[\s\S]*confirm-booking/, "confirmations is hard for confirm-booking");
    await page.locator(".graph-canvas canvas").first().waitFor();
    await page.getByLabel("Graph legend").getByText("observed = dashed line").first().waitFor();
    // nodes are coloured by resource family, and the map can follow one direction only
    const legend = page.getByLabel("Graph legend");
    await legend.getByText("colour = resource family", { exact: false }).waitFor();
    await legend.getByText("Applications", { exact: true }).waitFor();
    await legend.getByText("Databases", { exact: true }).waitFor();
    const countOf = async () => Number((await page.getByTestId("map-summary").innerText()).match(/^(\d+) resources/)[1]);
    const bothWays = await countOf();
    await page.getByLabel("Direction").selectOption("out");
    await page.waitForFunction((n) => { const m = document.querySelector("[data-testid=map-summary]")?.textContent.match(/^(\d+) resources/); return m && Number(m[1]) < n; }, bothWays);
    await page.getByLabel("Direction").selectOption("both");
    await page.waitForFunction((n) => document.querySelector("[data-testid=map-summary]")?.textContent.startsWith(n + " resources"), bothWays);

    // observed and inferred edges exist only while the valid time is inside the trace window
    const summary = page.getByTestId("map-summary");
    await page.getByText("0 observed, 0 inferred").first().waitFor();
    await page.getByLabel("Valid time (UTC)", { exact: false }).first().fill("2026-01-01T10:10");
    await page.getByText("1 inferred").first().waitFor();
    assert.match(await summary.innerText(), /[1-9]\d* observed, 1 inferred/);
    const relationships = page.getByRole("region", { name: "Relationships in this neighbourhood" });
    await relationships.locator("tbody tr").filter({ hasText: "candidateDependsOn" }).filter({ hasText: "Analytics" }).filter({ hasText: "inferred" }).waitFor();
    await relationships.locator("tbody tr").filter({ hasText: "calls" }).filter({ hasText: "Analytics" }).filter({ hasText: "observed" }).first().waitFor();
    if (shots.map) {
      await page.evaluate(() => {
        const header = document.querySelector(".topbar").getBoundingClientRect().height;
        const title = document.querySelector(".map-title").getBoundingClientRect().top + window.scrollY;
        window.scrollTo(0, title - header - 8);
        if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
      });
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(SCREENSHOTS, shots.map) });
    }
    // shortest supporting path from the centre to another resource: every hop names its statement
    const finder = page.getByTestId("path-finder");
    const targetSelect = finder.getByLabel("From the centre to");
    await page.waitForFunction(() => document.querySelectorAll("#path-target option").length > 10);
    const ordersOption = await targetSelect.locator("option", { hasText: /^orders-db · / }).first().getAttribute("value");
    await targetSelect.selectOption(ordersOption);
    await finder.getByText(/1 statement\(s\) link .* and orders-db/).waitFor();
    assert.match(await finder.locator("ol.path-hops li").first().innerText(), /—dependsOn→ orders-db/);
    await finder.getByRole("button", { name: "Inspect dependsOn claim" }).first().waitFor();
    await noHorizontalOverflow(page, "map");

    // what-if: marking rate-cache unavailable degrades accepting bookings; nothing is written
    await page.getByText("Structural what-if; nothing is written.", { exact: false }).first().waitFor();
    await page.getByRole("checkbox", { name: /rate-cache/ }).check();
    await page.getByTestId("capability").filter({ hasText: "Accept freight bookings" }).getByText("Degraded").first().waitFor();

    // 4. open the ownedBy claim
    await relationships.getByRole("button", { name: "Inspect ownedBy claim" }).click();
    const claim = page.getByRole("dialog", { name: "Claim inspector" });
    await claim.getByRole("heading", { name: /Booking API ownedBy team-booking-core/ }).waitFor();
    await claim.getByText("Learned late", { exact: false }).first().waitFor();
    await claim.getByText("catalog-owner-correction-1000").first().waitFor();
    await page.keyboard.press("Escape");
    await claim.waitFor({ state: "detached" });

    // 5. history: same valid time, two knowledge times, two owners
    await goTo(page, "History");
    await page.locator("#valid-time").fill("2026-01-01T10:15");
    await page.locator("#known-time").fill("2026-01-01T10:20");
    const owner = page.getByTestId("owner-label");
    await page.getByTestId("owner-answer").filter({ hasText: "team-dispatch-platform" }).waitFor();
    assert.equal(await owner.innerText(), "team-dispatch-platform");
    await page.locator("#known-time").fill("2026-01-01T10:35");
    await page.getByTestId("owner-answer").filter({ hasText: "team-booking-core" }).waitFor();
    assert.equal(await owner.innerText(), "team-booking-core");
    await page.getByTestId("diff-summary").filter({ hasText: "2 change(s)" }).waitFor();
    await page.getByRole("heading", { name: "Late correction (2)" }).waitFor();
    if (shots.history) {
      await page.getByRole("heading", { level: 1, name: "History" }).scrollIntoViewIfNeeded();
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(SCREENSHOTS, shots.history) });
    }
    await noHorizontalOverflow(page, "history");

    // 6. export the evidence bundle for the ownership claim
    await page.getByRole("region", { name: "Ownership claims in effect at this pair of times" }).getByRole("button", { name: "Inspect claim" }).click();
    await claim.getByRole("heading", { name: /ownedBy team-booking-core/ }).waitFor();
    const [download] = await Promise.all([page.waitForEvent("download"), claim.getByRole("button", { name: "Download evidence bundle" }).click()]);
    assert.match(download.suggestedFilename(), /^evidence-bundle-a_[a-z0-9]+\.json$/);
    const bundle = JSON.parse(fs.readFileSync(await download.path(), "utf8"));
    assert.equal(bundle.contract, "ucio-evidence-bundle");
    assert.equal(bundle.assertions.length, 1);
    assert.equal(bundle.assertions[0].predicate, "ownedBy");
    assert.match(bundle.bundle_digest, /^sha256:/);
    await claim.getByText("Evidence bundle downloaded", { exact: false }).first().waitFor();
    await claim.getByRole("button", { name: /Close/ }).click();
    await claim.waitFor({ state: "detached" });

    // 7. coverage and quality
    await goTo(page, "Coverage & quality");
    await page.getByRole("heading", { level: 1, name: "Coverage and quality" }).waitFor();
    await page.getByText("access_denied").first().waitFor();
    await page.getByText("AWS::DynamoDB::Table").first().waitFor();
    await page.getByText("No live connector exists in this release", { exact: false }).first().waitFor();
    // desired configuration (reviewed plan) against observed state: the worker's planned scale-up is not called drift
    const driftPanel = page.getByTestId("drift");
    await driftPanel.getByText("0 drift · 1 planned change · 2 in sync", { exact: false }).waitFor();
    await driftPanel.getByText("spec_replicas: desired 3, observed 2", { exact: false }).first().waitFor();
    await driftPanel.getByText("planned-change", { exact: true }).first().waitFor();
    // model validation status: the twin says it is uncalibrated, and forecast scores are shown against the naive baseline
    await page.getByTestId("stale-sources").getByText("never", { exact: false }).waitFor();   // the scan that was denied access never completed
    const models = page.getByTestId("model-validation");
    await models.getByText("uncalibrated, synthetic").first().waitFor();
    await models.getByText("seasonal-naive").first().waitFor();
    await models.getByText("nothing has been compared with a real system", { exact: false }).waitFor();
    await noHorizontalOverflow(page, "quality");

    assert.deepEqual(problems, [], "no console errors, page errors, failed requests or HTTP error responses");
  } finally {
    await context.close();
  }
}

test("M3 walkthrough at desktop width (1280x800)", async () => {
  await walkthrough({ width: 1280, height: 800 }, { map: "dependency-map-desktop.png" });
});

test("M3 walkthrough at narrow width (390x844)", async () => {
  await walkthrough({ width: 390, height: 844 }, { history: "history-narrow.png" });
});
