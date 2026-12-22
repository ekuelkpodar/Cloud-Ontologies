// A conflict between two sources is decided by an operator: the decision and its reason are shown, both claims stay
// inspectable, and the conflict can be reopened. An analyst sees conflicts but no way to decide them.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { startServer, watchPage } = require("./helper.cjs");

for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
  test(`conflict decision at ${viewport.width}x${viewport.height}`, { timeout: 200000 }, async () => {
    const server = await startServer();           // own store: this test writes
    const browser = await chromium.launch();
    try {
      const page = await browser.newPage({ viewport });
      page.setDefaultTimeout(20000);
      const problems = watchPage(page);
      await page.goto(server.baseURL + "/");
      const toggle = page.getByRole("button", { name: "Menu" });
      if (await toggle.isVisible()) await toggle.click();
      await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name: "Coverage & quality", exact: true }).click();
      const table = page.getByRole("region", { name: "Conflicting claims" });
      await table.waitFor();
      const row = table.locator("tbody tr").first();
      assert.match(await row.innerText(), /unresolved/);
      assert.equal(await table.getByRole("button", { name: "Record" }).count(), 0, "an analyst cannot decide");

      await page.getByLabel("Demo identity").selectOption("demo-freight-operator");
      await page.locator(".identity-who").filter({ hasText: "operator" }).waitFor();
      const record = row.getByRole("button", { name: "Record" });
      await record.waitFor();
      assert.ok(await record.isDisabled(), "a reason is required");
      await row.getByLabel(/^Decision for conflict/).selectOption("prefer-a");
      await row.getByLabel(/^Reason for the decision/).fill("the service catalog is the system of record");
      await record.click();
      await row.getByText(/prefer a_[a-z0-9]+ — operator@demo-freight/).waitFor();
      // both claims are still there to inspect
      await row.getByRole("button", { name: "Claim B" }).click();
      const drawer = page.getByRole("dialog");
      await drawer.waitFor();
      await page.keyboard.press("Escape");
      await drawer.waitFor({ state: "detached" });

      // the only choice left is to reopen, which makes it unresolved again
      assert.deepEqual(await row.getByLabel(/^Decision for conflict/).locator("option").allInnerTexts(), ["Reopen"]);
      await row.getByLabel(/^Reason for the decision/).fill("new evidence arrived");
      await row.getByRole("button", { name: "Record" }).click();
      await row.getByText("unresolved").waitFor();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.ok(overflow <= 1, `page scrolls horizontally by ${overflow}px`);
      assert.deepEqual(problems, []);
    } finally {
      await browser.close();
      await server.stop();
    }
  });
}
