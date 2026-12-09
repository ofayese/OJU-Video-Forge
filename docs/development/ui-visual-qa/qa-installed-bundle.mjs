export default async function run(page) {
    const stamp = Date.now();
    const username = `qa-installed-${stamp}`;
    const password = `qa-${crypto.randomUUID()}-${crypto.randomUUID()}`;

    await page.waitForSelector(".ovf-login", { timeout: 15000 });
    const login = await page.evaluate(() => ({
        brand: document.querySelector(".ovf-login-head h1")?.textContent,
        primary: Array.from(document.querySelectorAll(".ovf-button")).map(b => b.textContent.trim()).slice(0, 3),
        theme: document.documentElement.getAttribute("data-theme"),
        railPresent: Boolean(document.querySelector(".ovf-rail")),
    }));

    await page.getByRole("button", { name: "Create account" }).click();
    await page.locator("#username").fill(username);
    await page.locator("#password").fill(password);
    await page.getByRole("button", { name: "Create account and sign in" }).click();
    await page.waitForSelector(".ovf-app", { timeout: 20000 });

    await page.keyboard.press("Control+n");
    await page.waitForSelector("#new-project-name", { timeout: 5000 });
    await page.locator("#new-project-name").fill("Installed bundle check");
    await page.getByRole("button", { name: "Create Project" }).last().click();
    await page.waitForTimeout(700);

    const shell = await page.evaluate(() => ({
        rail: Boolean(document.querySelector(".ovf-rail")),
        railItems: Array.from(document.querySelectorAll(".ovf-rail-item")).map(b => (b.getAttribute("aria-label") || "").trim()).filter(Boolean),
        topbar: Boolean(document.querySelector(".ovf-topbar")),
        backendChip: Array.from(document.querySelectorAll(".ovf-status-chip")).map(e => e.textContent.trim()),
        mainRegion: Boolean(document.querySelector(".ovf-main-scroll")),
    }));

    const workspaces = {};
    for (const label of ["AI Video Studio", "Narration Studio", "Timeline Editor", "Production Queue", "Review Center", "Finished Creations"]) {
        await page.getByRole("button", { name: label, exact: true }).first().click({ force: true });
        await page.waitForTimeout(700);
        workspaces[label] = await page.locator(".ovf-main-scroll h2").first().innerText();
    }

    const errors = await page.evaluate(() => ({
        bareNotFound: Array.from(document.querySelectorAll(".ovf-main-scroll")).some(m => /\bNot Found\b/.test(m.innerText)) && !document.querySelector("[role=alert]"),
        errorNotices: document.querySelectorAll(".ovf-error-notice").length,
        emptyStates: document.querySelectorAll(".ovf-empty-state").length,
    }));

    await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/installed-bundle-shell.png" });
    return { login, shell, workspaces, errors, username };
}
