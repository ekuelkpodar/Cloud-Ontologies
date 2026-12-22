// The typed capability calls: the list, one successful call, one the browser refuses to send, one the server refuses.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { startServer, watchPage } = require("./helper.cjs");

for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
  test(`capabilities at ${viewport.width}x${viewport.height}`, { timeout: 200000 }, async () => {
    const server = await startServer();
    const browser = await chromium.launch();
    try {
      const page = await browser.newPage({ viewport });
      page.setDefaultTimeout(20000);
      // the one failure this test provokes on purpose: a call with an argument the server must reject
      const problems = watchPage(page, (kind, text) => /422/.test(text) && /capabilities\/explain_relationship|Failed to load resource/.test(text));
      await page.goto(server.baseURL + "/");
      const toggle = page.getByRole("button", { name: "Menu" });
      if (await toggle.isVisible()) await toggle.click();
      await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name: "Capabilities", exact: true }).click();
      await page.getByRole("heading", { level: 1, name: "Capabilities" }).waitFor();
      await page.getByText("execute a proposal").waitFor();
      assert.equal(await page.locator('[data-testid^="capability-"]').count(), 9, "nine capabilities are listed");

      // a successful call returns data for the caller's tenant
      const list = page.getByTestId("capability-list_resources");
      await list.getByRole("button", { name: "Call list_resources" }).click();
      const result = page.getByTestId("result-list_resources");
      await result.waitFor();
      assert.match(await result.innerText(), /demo-freight/);

      // text that is not JSON is never sent
      await list.getByLabel("Arguments (JSON)").fill("{not json");
      await list.getByRole("button", { name: "Call list_resources" }).click();
      await list.getByText("The arguments are not valid JSON.").waitFor();

      // an argument outside the declared pattern is refused by the server, and the refusal is shown
      const explain = page.getByTestId("capability-explain_relationship");
      await explain.getByLabel("Arguments (JSON)").fill('{"assertion_id": "DROP TABLE"}');
      await explain.getByRole("button", { name: "Call explain_relationship" }).click();
      await explain.getByText("The server refused the call").waitFor();
      assert.equal(await page.getByTestId("result-explain_relationship").count(), 0);

      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.ok(overflow <= 1, `page scrolls horizontally by ${overflow}px`);
      assert.deepEqual(problems, []);
    } finally {
      await browser.close();
      await server.stop();
    }
  });
}
