export default async function run(page) {
    const stamp = Date.now();
    const username = `qa-inst2-${stamp}`;
    const password = `qa-${crypto.randomUUID()}-${crypto.randomUUID()}`;

    await page.waitForSelector(".ovf-login", { timeout: 15000 });
    await page.getByRole("button", { name: "Create account" }).click();
    await page.locator("#username").fill(username);
    await page.locator("#password").fill(password);
    const before = await page.evaluate(() => ({
        registerMode: !document.body.innerText.includes("Use an existing account"),
        user: document.querySelector("#username")?.value,
        passLen: document.querySelector("#password")?.value?.length,
    }));
    await page.getByRole("button", { name: "Create account and sign in" }).click();
    // Wait on genuine application state — the authenticated rail, or a visible
    // validation error — instead of a fixed delay, so a slow-but-successful
    // sign-in is never misreported as "still on Sign in".
    let outcome = "timeout";
    try {
        await Promise.race([
            page.waitForSelector(".ovf-app .ovf-rail", { timeout: 30000 }).then(() => { outcome = "shell"; }),
            page.waitForSelector('.ovf-login [role="alert"]', { timeout: 30000 }).then(() => { outcome = "alert"; }),
        ]);
    } catch { /* outcome stays "timeout" */ }
    const after = await page.evaluate(() => ({
        shell: Boolean(document.querySelector(".ovf-app .ovf-rail")),
        onLogin: Boolean(document.querySelector(".ovf-login")),
        alert: document.querySelector('[role="alert"]')?.textContent ?? null,
        body: document.body.innerText.slice(0, 160),
    }));
    return { username, before, outcome, after };
}
