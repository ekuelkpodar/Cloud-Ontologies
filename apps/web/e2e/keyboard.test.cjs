// Keyboard only: skip link, opening a drawer with Enter, focus kept inside it, nested drawers, focus returned on close.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { startServer, watchPage } = require("./helper.cjs");

const active = (page) => page.evaluate(() => {
  const el = document.activeElement;
  return { tag: el.tagName, text: (el.textContent || "").trim().slice(0, 40), inDialog: !!el.closest("[role=dialog]"),
           dialog: el.closest("[role=dialog]")?.querySelector("h2")?.textContent ?? null, id: el.id };
});

test("the workspace can be used from the keyboard alone", { timeout: 200000 }, async () => {
  const server = await startServer();
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    page.setDefaultTimeout(20000);
    const problems = watchPage(page);
    await page.goto(server.baseURL + "/explorer");
    await page.getByRole("region", { name: "Resources" }).getByRole("button").first().waitFor();

    // a page change puts focus on the content, so Tab starts there; the skip link is the first control of the document and
    // takes a keyboard user from the top of the page past the navigation
    assert.equal((await active(page)).id, "main", "focus starts on the main content after a page loads");
    const first = await page.evaluate(() => document.querySelector("a[href],button,input,select,textarea")?.textContent.trim());
    assert.equal(first, "Skip to content");
    await page.locator("a.skip-link").focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Tab");
    assert.ok(await page.evaluate(() => !!document.activeElement.closest("main")), "after the skip link the next stop is inside the main content");

    // filter by typing, then reach the row's button and open it with Enter
    await page.getByLabel("Text (label or native kind)").focus();
    await page.keyboard.type("Booking API");
    const row = page.getByRole("region", { name: "Resources" }).getByRole("button", { name: "Booking API", exact: true });
    await row.waitFor();
    await page.getByText("1 resource(s) match the filters").first().waitFor();
    let reached = false;
    for (let i = 0; i < 40 && !reached; i++) {
      await page.keyboard.press("Tab");
      const now = await active(page);
      reached = now.tag === "BUTTON" && now.text === "Booking API";
    }
    assert.ok(reached, "the resource button is reachable with Tab");
    await page.keyboard.press("Enter");
    const drawer = page.getByRole("dialog", { name: "Resource details" });
    await drawer.getByRole("heading", { name: "Booking API" }).waitFor();
    assert.deepEqual([(await active(page)).inDialog, (await active(page)).text.startsWith("Close")], [true, true], "focus moves to the drawer's close button");

    // Tab never leaves the open drawer, in either direction
    await drawer.getByRole("button", { name: /^Inspect( .*)? claim$/ }).first().waitFor();
    const stops = new Set();
    for (let i = 0; i < 60; i++) {
      await page.keyboard.press("Tab");
      const now = await active(page);
      assert.ok(now.inDialog, `Tab left the drawer at step ${i} (${now.tag} ${now.text})`);
      stops.add(now.tag + now.text + now.id);
    }
    assert.ok(stops.size >= 3, "several controls inside the drawer are reachable");
    await drawer.locator("[data-drawer-close]").focus();
    await page.keyboard.press("Shift+Tab");
    assert.ok((await active(page)).inDialog, "Shift+Tab from the first control wraps inside the drawer");

    // a claim opened from inside the drawer stacks on top; Escape closes only the top one and focus goes back to its opener
    const inspect = drawer.getByRole("button", { name: /^Inspect( .*)? claim$/ }).first();
    await inspect.focus();
    const openerText = (await active(page)).text;
    await page.keyboard.press("Enter");
    const claim = page.getByRole("dialog", { name: "Claim inspector" });
    await claim.waitFor();
    assert.equal((await active(page)).dialog, "Claim inspector");
    for (let i = 0; i < 25; i++) {
      await page.keyboard.press("Tab");
      assert.equal((await active(page)).dialog, "Claim inspector", "Tab stays in the top drawer");
    }
    await page.keyboard.press("Escape");
    await claim.waitFor({ state: "detached" });
    await drawer.waitFor();
    const back = await active(page);
    assert.deepEqual([back.dialog, back.text], ["Resource details", openerText], "focus returns to the control that opened the claim");
    await page.keyboard.press("Escape");
    await drawer.waitFor({ state: "detached" });
    const home = await active(page);
    assert.deepEqual([home.inDialog, home.text], [false, "Booking API"], "focus returns to the row that opened the drawer");

    // every interactive control shows where focus is, on every page of the workspace
    const sweep = () => page.evaluate(() => {
      const bad = [];
      for (const el of document.querySelectorAll("main button, main a[href], main select, main input, nav a")) {
        if (el.offsetParent === null || el.disabled) continue;
        el.focus();
        if (document.activeElement !== el) continue;       // not focusable right now
        const s = getComputedStyle(el);
        const outlined = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0;
        if (!outlined && s.boxShadow === "none") bad.push(el.tagName + " " + (el.textContent || el.id).trim().slice(0, 30));
      }
      return bad;
    });
    assert.deepEqual(await sweep(), [], "explorer: controls without a visible focus indicator");
    const pages = await page.getByRole("navigation", { name: "Views" }).getByRole("link").evaluateAll((links) => links.map((a) => a.getAttribute("href")));
    assert.ok(pages.length >= 10, "the navigation lists the workspace pages");
    for (const href of pages) {
      await page.goto(server.baseURL + href);
      await page.locator("main h1").first().waitFor();
      await page.waitForLoadState("networkidle");
      assert.deepEqual(await sweep(), [], `${href}: controls without a visible focus indicator`);
      const unnamed = await page.evaluate(() => Array.from(document.querySelectorAll("main button, main a[href], main select, main input:not([type=hidden]), main textarea"))
        .filter((el) => el.offsetParent !== null)
        .filter((el) => !((el.textContent || "").trim() || el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || el.getAttribute("title")
          || (el.id && document.querySelector(`label[for="${el.id}"]`)) || el.closest("label")))
        .map((el) => el.tagName + "#" + el.id));
      assert.deepEqual(unnamed, [], `${href}: controls without an accessible name`);
    }
    assert.deepEqual(problems, []);
  } finally {
    await browser.close();
    await server.stop();
  }
});
