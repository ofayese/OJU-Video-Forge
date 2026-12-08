// QA: narrow-window drawer, AI accordions, keyboard-shortcut navigation and
// the Timeline radio/interaction behaviour at 1280x720.
export default async function run(page) {
  const stamp = Date.now();
  const username = `qa-narrow-${stamp}`;
  // Synthetic QA credential, generated at run time; no literal secret is stored.
  const password = `qa-${crypto.randomUUID()}-${crypto.randomUUID()}`;

  await page.waitForSelector(".ovf-login", { timeout: 15000 });
  await page.getByRole("button", { name: "Create account" }).click();
  await page.locator("#username").fill(username);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "Create account and sign in" }).click();
  await page.waitForSelector(".ovf-app", { timeout: 15000 });

  await page.keyboard.press("Control+n");
  await page.waitForSelector("#new-project-name", { timeout: 5000 });
  await page.locator("#new-project-name").fill("QA narrow window");
  await page.getByRole("button", { name: "Create Project" }).last().click();
  await page.waitForTimeout(600);

  // Navigate by keyboard shortcut to AI Studio, then expand the first accordion.
  await page.keyboard.press("Control+3");
  await page.waitForTimeout(500);
  const ratioText = await page.locator(".ovf-segmented").first().innerText().catch(() => "no segmented control");
  await page.getByRole("button", { name: /Negative prompt/i }).click();
  await page.waitForTimeout(300);
  const negativeOpen = await page.locator("#negative-content").isVisible();
  await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/17-ai-accordion.png" });

  // Toggle the inspector; confirm it opens.
  await page.getByRole("button", { name: "Show inspector" }).click();
  await page.waitForTimeout(400);
  const inspectorOpen = await page.locator(".ovf-inspector").isVisible();
  await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/18-inspector.png" });
  await page.getByRole("button", { name: "Close inspector" }).click();

  // Narrow window → the inspector should switch to a drawer and the rail to icons.
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.getByRole("button", { name: "Show inspector" }).click();
  await page.waitForTimeout(400);
  const drawer = await page.locator(".ovf-inspector.is-drawer").isVisible();
  await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/19-narrow-drawer.png" });
  await page.getByRole("button", { name: "Close inspector" }).click();

  // Keyboard: Ctrl+5 should reach the Timeline Editor.
  await page.keyboard.press("Control+5");
  await page.waitForTimeout(400);
  const timelineHeading = await page.locator("h2").first().innerText();

  // Return to a wide viewport for the rest of the evidence set.
  await page.setViewportSize({ width: 1920, height: 1080 });

  return { ratioText, negativeOpen, inspectorOpen, drawer, timelineHeading };
}
