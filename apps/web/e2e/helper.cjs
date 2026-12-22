// Shared e2e helper. It builds nothing (expects apps/web/dist), starts the Python API on a free
// loopback port with a fresh data dir under os.tmpdir(), and stops only the process it started.
// Playwright is a pinned devDependency; its Chromium comes from PLAYWRIGHT_BROWSERS_PATH or `npx playwright install chromium`.
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const WEB_ROOT = path.resolve(__dirname, "..");
const REPO_ROOT = path.resolve(WEB_ROOT, "..", "..");
const DIST = path.join(WEB_ROOT, "dist");
const SCREENSHOTS = path.join(WEB_ROOT, "screenshots");

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

async function startServer() {
  if (!fs.existsSync(path.join(DIST, "index.html"))) {
    throw new Error(`${DIST}/index.html is missing: run "npm run build" before "npm run e2e"`);
  }
  const python = process.env.UCIO_PYTHON || path.join(REPO_ROOT, ".venv", "bin", "python");
  if (!fs.existsSync(python)) throw new Error(`Python interpreter not found at ${python} (run "make setup" or set UCIO_PYTHON)`);
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "ucio-web-e2e-"));
  const port = await freePort();
  const output = [];
  const child = spawn(python, ["-m", "aci.cli.main", "serve", "--data-dir", dataDir, "--port", String(port), "--host", "127.0.0.1", "--static", DIST], {
    cwd: REPO_ROOT,
    stdio: ["ignore", "pipe", "pipe"],
  });
  child.stdout.on("data", (b) => output.push(String(b)));
  child.stderr.on("data", (b) => output.push(String(b)));
  let exited = false;
  child.once("exit", () => { exited = true; });

  const baseURL = `http://127.0.0.1:${port}`;
  const stop = async () => {
    if (!exited) {
      const done = new Promise((resolve) => child.once("exit", resolve));
      child.kill("SIGTERM");
      const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
      await done;
      clearTimeout(timer);
    }
    fs.rmSync(dataDir, { recursive: true, force: true });
  };

  const deadline = Date.now() + 90000;
  for (;;) {
    if (exited) {
      await stop();
      throw new Error(`API server exited before becoming healthy:\n${output.join("")}`);
    }
    try {
      const res = await fetch(`${baseURL}/v1/health`);
      if (res.ok) break;
    } catch {
      /* not listening yet */
    }
    if (Date.now() > deadline) {
      await stop();
      throw new Error(`API server did not become healthy in 90 s:\n${output.join("")}`);
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  return { baseURL, stop, dataDir, python };
}

/** Collects console errors, uncaught page errors, failed requests and HTTP error responses. */
function watchPage(page, allow = () => false) {
  const problems = [];
  // `allow(kind, text)` lets a test name the one failure it provokes on purpose (e.g. a 403 it asserts on).
  page.on("console", (msg) => { if (msg.type() === "error" && !allow("console", `${msg.text()} ${msg.location().url || ""}`)) problems.push(`console error: ${msg.text()}`); });
  page.on("pageerror", (err) => problems.push(`page error: ${err.message}`));
  page.on("requestfailed", (req) => problems.push(`request failed: ${req.method()} ${req.url()} ${req.failure() ? req.failure().errorText : ""}`));
  page.on("response", (res) => { if (res.status() >= 400 && !allow("response", `${res.status()} ${res.url()}`)) problems.push(`HTTP ${res.status()}: ${res.request().method()} ${res.url()}`); });
  return problems;
}

module.exports = { startServer, watchPage, SCREENSHOTS };
