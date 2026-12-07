import { expect, test } from "@playwright/test";

test("cockpit shows the committed evidence for each uploaded payment", async ({ page }) => {
  test.skip(!process.env.EXPECTED_ACTIVITY, "Started by the investigation database fixture");
  const expected = JSON.parse(process.env.EXPECTED_ACTIVITY);
  const api = process.env.UPLOAD_TEST_HTTP_URL;
  await page.route("http://localhost:8000/**", route =>
    route.continue({ url: api + new URL(route.request().url()).pathname }));
  await page.goto("/data-ops");
  await page.locator('input[type="file"]').setInputFiles({
    name: "activity.csv", mimeType: "text/csv", buffer: Buffer.from(process.env.TARGET_LEDGER),
  });
  await expect(page.getByRole("status")).toContainText("2 rows inserted");
  // The receipt can arrive before both graphs pause.
  await expect.poll(async () => (await (await page.request.get(api + "/cases/pending")).json()).length,
                    { timeout: 30000 }).toBe(2);
  await page.goto("/");
  for (const [account, ids] of Object.entries(expected)) {
    await page.getByRole("button").filter({ hasText: account + "..." }).click();
    const count = ids.length;
    await page.getByText(count + " prior " + (count === 1 ? "payment" : "payments") + " in seven days", { exact: true }).click();
    const rows = page.getByRole("table", { name: "Supporting payments" }).locator("tbody tr td:first-child");
    await expect(rows).toHaveText(ids);
    await expect(page.getByText("RULE-BASED FINDINGS")).toBeVisible();
  }
});
