export default async function run(page) {
    const stamp = Date.now();
    const username = `qa-inst2-${stamp}`;
    const password = `qa-${crypto.randomUUID()}-${crypto.randomUUID()}`;

    await page.waitForSelector(".ovf-login", { timeout: 15000 });
    await page.getByRole("button", { name: "Create account" }).click();
    await page.locator("#username").fill(username);
    await page.locator("#password").fill(password);
    await page.getByRole("button", { name: "Create account and sign in" }).click();
    // Wait for the workspace shell itself, not a fixed delay (login is async).
    await page.waitForSelector(".ovf-app .ovf-rail", { timeout: 25000 });
    await page.waitForTimeout(500);
    await page.keyboard.press("Control+n");
    await page.waitForSelector("#new-project-name", { timeout: 5000 });
    await page.locator("#new-project-name").fill("Installed bundle verification");
    await page.getByRole("button", { name: "Create Project" }).last().click();
    await page.waitForTimeout(1200);

    const results = {};
    for (const [label, expect] of [
        ["AI Video Studio", "Create a clip from a prompt"],
        ["Narration Studio", "Narrate an existing recording"],
        ["Timeline Editor", "Assemble and render"],
        ["Production Queue", "Jobs & renders"],
        ["Review Center", "Human approval queue"],
        ["Finished Creations", "Approved deliverables"],
        ["Home", null],
    ]) {
        const btn = page.getByRole("button", { name: label, exact: true }).first();
        await btn.scrollIntoViewIfNeeded();
        await btn.click();
        // Wait for the workspace heading to actually change, not a fixed delay.
        await page.waitForFunction((want) => {
            const h = document.querySelector(".ovf-main-scroll h2");
            return h && (!want || h.textContent.includes(want));
        }, expect, { timeout: 6000 });
        results[label] = await page.locator(".ovf-main-scroll h2").first().innerText();
    }

    const backend = await page.locator(".ovf-status-chip").first().innerText().catch(() => "");
    const errors = await page.evaluate(() => ({
        bareNotFound: /\bNot Found\b/.test(document.querySelector(".ovf-main-scroll")?.innerText || "") && !document.querySelector("[role=alert]"),
        errorNotices: document.querySelectorAll(".ovf-error-notice").length,
    }));
    await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/installed-bundle-shell.png" });
    return { results, backend, errors };
}
