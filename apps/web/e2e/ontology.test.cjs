// The ontology browser: a term's validation constraints, the packaged queries that use it, and the version history.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { startServer, watchPage } = require("./helper.cjs");

for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
  test(`ontology browser at ${viewport.width}x${viewport.height}`, { timeout: 200000 }, async () => {
    const server = await startServer();
    const browser = await chromium.launch();
    try {
      const page = await browser.newPage({ viewport });
      page.setDefaultTimeout(20000);
      const problems = watchPage(page);
      await page.goto(server.baseURL + "/");
      const toggle = page.getByRole("button", { name: "Menu" });
      if (await toggle.isVisible()) await toggle.click();
      await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name: "Ontology", exact: true }).click();
      await page.getByRole("heading", { level: 1, name: "Ontology browser" }).waitFor();

      // a class that a shape targets shows each rule in words, with the message and the repair
      await page.getByLabel("Search terms").fill("DependencyAssertion");
      await page.getByRole("button", { name: /^DependencyAssertion\s*class/ }).click();
      const constraints = page.getByTestId("term-constraints");
      const rows = constraints.locator("tbody tr");
      await rows.first().waitFor();
      assert.ok((await rows.count()) >= 3, "several constraints are listed");
      assert.match(await constraints.innerText(), /exactly 1|at least 1/);
      // the packaged queries that use the term, with their text
      const queries = page.getByTestId("term-queries");
      const soft = queries.locator("details", { hasText: "cq05-soft-dependency-fallback.rq" });
      await soft.locator("summary").click();
      assert.match(await soft.locator("pre").innerText(), /SELECT[\s\S]*u:DependencyAssertion/);

      // a constrained property links to its own entry, which says where it is constrained
      await page.getByLabel("Search terms").fill("Assertion");
      await page.getByLabel("Kind").selectOption("class");
      await page.getByRole("button", { name: /^Assertion\s*class/ }).click();
      await constraints.getByText("An assertion must belong to exactly one tenant.").waitFor();
      await constraints.getByRole("button", { name: "tenant", exact: true }).click();
      await constraints.getByText(/constrained where it is used on: .*Assertion/).waitFor();

      // version history comes from the changelog file
      const changes = page.getByTestId("ontology-changes");
      await changes.getByRole("heading", { name: /0\.1\.0 · 2026-12-20/ }).waitFor();
      await changes.getByText("First release.", { exact: false }).waitFor();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.ok(overflow <= 1, `page scrolls horizontally by ${overflow}px`);
      assert.deepEqual(problems, []);
    } finally {
      await browser.close();
      await server.stop();
    }
  });
}
