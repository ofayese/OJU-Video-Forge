// Read-only UI probe: what does the signed-out page actually render?
// Uses the local Chromium build via the bundled Playwright driver. No credentials.
const { chromium } = require("playwright");

const exe = process.env.LOCALAPPDATA + "\\ms-playwright\\chromium-1248\\chrome-win64\\chrome.exe";

(async () => {
    const browser = await chromium.launch({ executablePath: exe });
    const page = await browser.newPage();
    await page.goto("http://127.0.0.1:5173", { waitUntil: "networkidle" });
    const info = {
        title: await page.title(),
        heading: await page.textContent("#login-heading"),
        inputs: await page.$$eval("input", (nodes) => nodes.map((n) => `${n.id}:${n.type}`)),
        buttons: await page.$$eval("button", (nodes) => nodes.map((n) => n.textContent.trim())),
        hasDeliverables: (await page.locator("#deliverables-heading").count()) > 0,
    };
    console.log(JSON.stringify(info, null, 2));
    await browser.close();
})().catch((err) => {
    console.error("ERR", err.message);
    process.exit(1);
});
