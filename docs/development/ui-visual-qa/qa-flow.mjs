// QA script: sign in (or register) on the redesigned desktop shell and capture
// the major workspaces as screenshots. Writes PNGs next to this file.
const stamp = Date.now();
const username = `qa-ui-${stamp}`;
// Synthetic QA credential, generated at run time; no literal secret is stored.
const password = `qa-${crypto.randomUUID()}-${crypto.randomUUID()}`;

export default async function run(page, ui) {
    const results = {};
    await page.waitForSelector(".ovf-login", { timeout: 15000 });
    results.login = await ui.snapshot();

    // Register through the real UI path (button + form), then sign in.
    await page.getByRole("button", { name: "Create account" }).click();
    await page.locator("#username").fill(username);
    await page.locator("#password").fill(password);
    await page.getByRole("button", { name: "Create account and sign in" }).click();

    await page.waitForSelector(".ovf-shell, .ovf-app", { timeout: 15000 });
    await page.waitForTimeout(600);

    const shot = async (name) => {
        await page.screenshot({ path: `docs/reviews/evidence/2026-12-08-desktop-m7/${name}.png`, fullPage: false });
    };
    await shot("01-home");
    results.home = await ui.snapshot();

    // Create a project through Ctrl+N.
    await page.keyboard.press("Control+n");
    await page.waitForSelector("#new-project-name", { timeout: 5000 });
    await page.locator("#new-project-name").fill("QA safety induction");
    await page.getByRole("button", { name: "Create Project" }).last().click();
    await page.waitForTimeout(600);
    await shot("02-project-created");

    const nav = async (label, name) => {
        await page.getByRole("button", { name: label, exact: true }).first().click();
        await page.waitForTimeout(500);
        await shot(name);
    };

    await nav("AI Video Studio", "03-ai-studio");
    await nav("Narration Studio", "04-narration");
    await nav("Timeline Editor", "05-timeline");
    await nav("Media Library", "06-media");
    await nav("Production Queue", "07-queue");
    await nav("Review Center", "08-review");
    await nav("Finished Creations", "09-deliverables");
    await nav("Your Workspace", "10-projects");
    await nav("Settings", "11-settings");
    await nav("Help & Shortcuts", "12-help");

    // Collapse the nav rail and verify the persisted preference key.
    await page.getByRole("button", { name: "Collapse navigation" }).click();
    await page.waitForTimeout(400);
    await shot("13-nav-collapsed");
    results.navCollapsed = await page.evaluate(() => localStorage.getItem("oju.shell.navCollapsed"));
    await page.getByRole("button", { name: "Expand navigation" }).click();

    // Command palette.
    await page.keyboard.press("Control+k");
    await page.waitForTimeout(300);
    await shot("14-command-palette");
    await page.keyboard.press("Escape");

    results.username = username;
    results.finalSnapshot = await ui.snapshot();
    return results;
}
