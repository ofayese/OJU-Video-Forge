// Plumbing dry-run for deployments/browser-accept-deliverables.cjs.
//
// Launches the same browser executable the driver uses, opens the app, confirms
// the login form is reachable, submits an obviously wrong password, and confirms
// the rejection path renders and no Deliverables section appears when signed
// out. No real credential, no project access, no accepted login.
const path = require("path");
const os = require("os");
const fs = require("fs");

const root = process.env.PLAYWRIGHT_NODE_MODULES
    || path.join(os.homedir(), ".cache", "codex-runtimes", "codex-primary-runtime",
        "dependencies", "node", "node_modules");
const { chromium } = require(path.join(root, "playwright"));

const base = path.join(process.env.LOCALAPPDATA, "ms-playwright");
const dir = fs.readdirSync(base).filter((n) => n.startsWith("chromium-")).sort().reverse()[0];
const exe = path.join(base, dir, "chrome-win64", "chrome.exe");

(async () => {
    const result = { chromium: exe, checks: {} };
    const browser = await chromium.launch({ headless: true, executablePath: exe });
    result.browser_version = browser.version;
    const page = await browser.newPage();
    await page.goto("http://127.0.0.1:5173", { waitUntil: "networkidle" });
    result.checks.login_form_visible = (await page.locator("#login-heading").count()) === 1
        && (await page.locator("#username").count()) === 1
        && (await page.locator("#password").count()) === 1;
    result.checks.no_deliverables_when_signed_out =
        (await page.locator("#deliverables-heading").count()) === 0;
    await page.fill("#username", "ojutest");
    await page.fill("#password", "definitely-not-the-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForLoadState("networkidle");
    const body = await page.innerText("body");
    result.checks.wrong_password_rejected = (await page.locator("text=Sign out").count()) === 0
        && (await page.locator("#deliverables-heading").count()) === 0;
    result.checks.error_rendered = /invalid|password|incorrect/i.test(body);
    await browser.close();
    result.ok = result.checks.login_form_visible && result.checks.no_deliverables_when_signed_out
        && result.checks.wrong_password_rejected && result.checks.error_rendered;
    console.log(JSON.stringify(result, null, 2));
    process.exit(result.ok ? 0 : 1);
})().catch((err) => { console.error("ERR", err.message); process.exit(1); });
