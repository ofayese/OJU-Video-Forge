// QA: the unsaved-edit dialog blocks navigation, Keep editing returns, and
// Discard continues. Captures the dialog for evidence.
export default async function run(page) {
  const stamp = Date.now();
  const username = `qa-leave-${stamp}`;
  const password = `qa-${crypto.randomUUID()}-${crypto.randomUUID()}`;

  await page.waitForSelector(".ovf-login", { timeout: 15000 });
  await page.getByRole("button", { name: "Create account" }).click();
  await page.locator("#username").fill(username);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "Create account and sign in" }).click();
  await page.waitForSelector(".ovf-app", { timeout: 20000 });
  await page.keyboard.press("Control+n");
  await page.waitForSelector("#new-project-name", { timeout: 5000 });
  await page.locator("#new-project-name").fill("QA leave guard");
  await page.getByRole("button", { name: "Create Project" }).last().click();
  await page.waitForTimeout(600);

  await page.keyboard.press("Control+5");
  await page.waitForSelector(".ovf-main-scroll", { timeout: 5000 });
  await page.waitForTimeout(400);
  await page.locator("details").nth(0).evaluate((node) => { node.open = true; });
  await page.waitForTimeout(300);
  const add = page.getByRole("button", { name: "Add caption", exact: true });
  await add.scrollIntoViewIfNeeded();
  await add.click({ force: true });
  await page.waitForTimeout(500);

  // Rail navigation is vetoed and the dialog is shown.
  await page.getByRole("button", { name: "AI Video Studio", exact: true }).first().click();
  await page.waitForTimeout(700);
  const dialog = page.locator('[role="dialog"]');
  const dialogTitle = (await dialog.locator("h2").innerText()) || null;
  const blocked = !(await page.getByText("Create a clip from a prompt").isVisible().catch(() => false));
  await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/20-unsaved-dialog.png" });

  // "Keep editing" stays on the timeline with the draft intact.
  await page.getByRole("button", { name: "Keep editing" }).click();
  await page.waitForTimeout(500);
  const stayed = await page.getByText("Assemble and render").isVisible();
  const stillDirty = await page.getByText("Unsaved edits").isVisible().catch(() => false);

  // Navigating again and choosing "Discard and continue" does move.
  await page.getByRole("button", { name: "AI Video Studio", exact: true }).first().click();
  await page.waitForTimeout(500);
  await page.getByRole("button", { name: "Discard and continue" }).click();
  await page.waitForTimeout(700);
  const navigated = await page.getByText("Create a clip from a prompt").isVisible().catch(() => false);

  return { dialogTitle, blocked, stayed, stillDirty, navigated };
}
