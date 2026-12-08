export default async function run(page) {
  const failed = [];
  page.on("response", (response) => {
    if (response.status() >= 400) failed.push({ status: response.status(), url: response.url() });
  });
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForTimeout(500);
  return { failed };
}
