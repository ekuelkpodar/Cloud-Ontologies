// The merged-record notice. The demo data holds no identity merge and the public API cannot record one,
// so this test records a merge in its own throwaway store (record_merge.py) and then looks at both records.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { chromium } = require("playwright");
const { startServer, watchPage } = require("./helper.cjs");

test("a merged record says what it absorbed, and the absorbed id leads to it", { timeout: 200000 }, async () => {
  const server = await startServer();
  const browser = await chromium.launch();
  try {
    const repo = path.resolve(__dirname, "..", "..", "..");
    const ids = JSON.parse(execFileSync(server.python, [path.join(__dirname, "record_merge.py"), server.dataDir], { cwd: repo, encoding: "utf8" }));
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    const problems = watchPage(page);
    await page.goto(server.baseURL);

    // the API answers for the absorbed id with the surviving record
    const detail = await page.evaluate(async (id) => (await fetch(`/v1/resources/${encodeURIComponent(id)}`, { headers: { Authorization: "Bearer demo-freight-analyst" } })).json(), ids.absorbed);
    assert.equal(detail.merged.resolved_to, ids.survivor);
    assert.deepEqual(detail.merged.members, [ids.survivor, ids.absorbed]);

    // explorer: one row is left for the two inventory records, and its drawer names the absorbed one
    const toggle = page.getByRole("button", { name: "Menu" });
    if (await toggle.isVisible()) await toggle.click();
    await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name: "Cloud explorer", exact: true }).click();
    await page.getByLabel("Text (label or native kind)").fill(detail.resource.label);
    const resources = page.getByRole("region", { name: "Resources" });
    const row = resources.getByRole("button", { name: detail.resource.label, exact: true });
    await row.first().waitFor();
    assert.equal(await row.count(), 1, "the absorbed record is not listed separately");
    await row.click();
    const drawer = page.getByRole("dialog", { name: "Resource details" });
    await drawer.getByText("This record absorbs 1 other identity record").waitFor();
    assert.ok((await drawer.innerText()).includes(ids.absorbed), "the absorbed id is named");
    await page.keyboard.press("Escape");

    // dependency map opened with the absorbed id shows the surviving record
    await page.goto(`${server.baseURL}/map/${encodeURIComponent(ids.absorbed)}`);
    await page.getByRole("heading", { level: 2, name: new RegExp(detail.resource.label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) }).waitFor();
    await page.getByText("which was merged into this record").first().waitFor();
    assert.match(await page.getByTestId("map-summary").innerText(), /^[1-9]\d* resources/, "the neighbourhood is the survivor's, not empty");
    assert.deepEqual(problems, []);
  } finally {
    await browser.close();
    await server.stop();
  }
});
