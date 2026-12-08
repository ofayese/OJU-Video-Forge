// QA: prove the Deliverables page names a real backend failure (404/403/500)
// instead of rendering an empty gallery.
export default async function run(page) {
  const stamp = Date.now();
  const username = `qa-err-${stamp}`;
  // Synthetic QA credential, generated at run time; no literal secret is stored.
  const password = `qa-${crypto.randomUUID()}-${crypto.randomUUID()}`;

  await page.waitForSelector(".ovf-login", { timeout: 15000 });
  await page.getByRole("button", { name: "Create account" }).click();
  await page.locator("#username").fill(username);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "Create account and sign in" }).click();
  await page.waitForSelector(".ovf-app", { timeout: 15000 });

  // A project must exist before a project-scoped workspace can load.
  await page.keyboard.press("Control+n");
  await page.waitForSelector("#new-project-name", { timeout: 5000 });
  await page.locator("#new-project-name").fill("QA error handling");
  await page.getByRole("button", { name: "Create Project" }).last().click();
  await page.waitForTimeout(600);

  // Force the deliverables endpoint to fail exactly as a missing route would.
  await page.route("**/v1/projects/*/deliverables*", (route) =>
    route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "Not Found" }) }));
  await page.getByRole("button", { name: "Finished Creations" }).first().click();
  await page.waitForTimeout(800);
  const errorText = await page.locator(".ovf-error-notice").innerText();
  await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/15-deliverables-error.png" });

  await page.unroute("**/v1/projects/*/deliverables*");
  await page.route("**/v1/projects/*/narrations*", (route) =>
    route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "Internal error" }) }));
  await page.getByRole("button", { name: "Review Center" }).first().click();
  await page.waitForTimeout(800);
  const reviewError = await page.locator(".ovf-error-notice").innerText();
  await page.screenshot({ path: "docs/reviews/evidence/2026-12-08-desktop-m7/16-review-error.png" });

  return { errorText, reviewError };
}
