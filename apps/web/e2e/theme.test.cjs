// The dark theme: follows the system setting on a first visit, can be switched by hand, is remembered, keeps text
// readable (WCAG AA contrast, measured on the rendered page) and redraws the graph.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { startServer, watchPage } = require("./helper.cjs");

// Contrast of each visible text element against the nearest opaque background behind it.
const WORST_CONTRAST = () => {
  const parse = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m[3] === undefined ? 1 : m[3] }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const backdrop = (el) => {
    for (let node = el; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.backgroundImage !== "none") return null;         // gradients are not measured
      const bg = parse(style.backgroundColor);
      if (bg.a === 1) return bg;
      if (bg.a > 0) return null;                                 // translucent layers are not measured
    }
    return parse(getComputedStyle(document.documentElement).backgroundColor);
  };
  let worst = { ratio: 99, text: "" };
  for (const el of document.querySelectorAll("main *, header *, nav *")) {
    const own = Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!own || !el.checkVisibility() || el.closest(":disabled, [aria-disabled='true'], svg")) continue;
    const style = getComputedStyle(el);
    if (Number(style.opacity) < 1) continue;
    const bg = backdrop(el);
    if (!bg) continue;
    const [hi, lo] = [lum(parse(style.color)), lum(bg)].sort((a, b) => b - a);
    const ratio = (hi + 0.05) / (lo + 0.05);
    if (ratio < worst.ratio) worst = { ratio, text: `${el.tagName}.${el.className}: ${el.textContent.trim().slice(0, 40)}` };
  }
  return worst;
};

// Controls fade between colours for a moment after a theme switch or a load; measure once the page has settled.
async function settledContrast(page) {
  let worst = await page.evaluate(WORST_CONTRAST);
  for (let attempt = 0; attempt < 15 && worst.ratio < 4.5; attempt += 1) {
    await page.waitForTimeout(200);
    worst = await page.evaluate(WORST_CONTRAST);
  }
  return worst;
}

test("dark theme: system setting, manual switch, contrast and graph", { timeout: 200000 }, async () => {
  const server = await startServer();
  const browser = await chromium.launch();
  try {
    // a first visit follows the system setting
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: "dark" });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    const problems = watchPage(page);
    const theme = () => page.evaluate(() => document.documentElement.dataset.theme);
    const background = () => page.evaluate(() => getComputedStyle(document.body.parentElement).backgroundColor);
    for (const path of ["/explorer", "/quality", "/governance", "/map"]) {
      await page.goto(server.baseURL + path);
      await page.getByRole("heading", { level: 1 }).waitFor();
      await page.waitForLoadState("networkidle");
      assert.equal(await theme(), "dark");
      const worst = await settledContrast(page);
      assert.ok(worst.ratio >= 4.5, `${path} in dark: contrast ${worst.ratio.toFixed(2)} on "${worst.text}"`);
    }
    const dark = await background();
    const toggle = page.getByRole("button", { name: "Dark theme" });
    assert.equal(await toggle.getAttribute("aria-pressed"), "true");

    // the graph is drawn with the theme's ink, and redrawn when the theme changes
    await page.locator(".graph-canvas canvas").first().waitFor();
    const ink = () => page.evaluate(() => document.querySelector("[data-ink]").dataset.ink.toLowerCase());
    assert.equal(await ink(), "#dfe6f0", "the graph is drawn with the dark theme's light ink");

    // switching by hand works, is announced through aria-pressed, and is remembered across a reload
    await toggle.click();
    assert.equal(await theme(), "light");
    assert.equal(await toggle.getAttribute("aria-pressed"), "false");
    assert.notEqual(await background(), dark);
    await page.waitForFunction(() => document.querySelector("[data-ink]").dataset.ink.toLowerCase() === "#1c2430");   // redrawn for the light theme
    const worstLight = await settledContrast(page);
    assert.ok(worstLight.ratio >= 4.5, `/map in light: contrast ${worstLight.ratio.toFixed(2)} on "${worstLight.text}"`);
    await page.reload();
    await page.getByRole("heading", { level: 1 }).waitFor();
    assert.equal(await theme(), "light", "the manual choice wins over the system setting after a reload");

    // narrow screens: the switch is reachable and nothing overflows sideways
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: "Dark theme" }).click();
    assert.equal(await theme(), "dark");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "no horizontal overflow");
    assert.deepEqual(problems, []);
  } finally {
    await browser.close();
    await server.stop();
  }
});
