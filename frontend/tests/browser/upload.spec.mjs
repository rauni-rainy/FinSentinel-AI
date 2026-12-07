import { expect, test } from "@playwright/test";

const file = { name: "ledger.csv", mimeType: "text/csv", buffer: Buffer.from("id,amount\n001,10\n") };

test("live ledger receipt", async ({ page }) => {
  test.skip(!process.env.UPLOAD_TEST_HTTP_URL, "Started by the PostgreSQL integration fixture");
  // Forward the browser's original multipart request to this test's isolated API.
  await page.route("**/upload-transactions", route =>
    route.continue({ url: process.env.UPLOAD_TEST_HTTP_URL + "/upload-transactions" }));
  await page.goto("/data-ops");
  await page.locator('input[type="file"]').setInputFiles({
    ...file, buffer: Buffer.from("id,amount\n001,12.34\n002,12.34\n002,12.34\n"),
  });
  await expect(page.getByRole("status")).toContainText("3 rows received");
  await expect(page.getByRole("status")).toContainText("2 rows inserted");
  await expect(page.getByText("2 rows inserted this session")).toBeVisible();
});

test("renders confirmed counts including zero and accumulates this session's receipts", async ({ page }) => {
  const counts = [0, 2];
  await page.route("**/upload-transactions", route => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postData()).toContain('filename="ledger.csv"');
    const inserted = counts.shift();
    return route.fulfill({ json: { rows_received: inserted === 0 ? 0 : 3, rows_inserted: inserted } });
  });
  await page.goto("/data-ops");
  for (const inserted of [0, 2]) {
    await page.locator('input[type="file"]').setInputFiles(file);
    await expect(page.getByRole("status")).toContainText(`${inserted} rows inserted`);
    await expect(page.getByText(/escalated to queue|fast-path deflected|pipeline complete/i)).toHaveCount(0);
    await page.getByRole("button", { name: "Upload another ledger" }).click();
  }
  await expect(page.getByText("2 successful uploads")).toBeVisible();
  await expect(page.getByText("2 rows inserted this session")).toBeVisible();
  expect(counts).toHaveLength(0);
});

test("invalid receipts and server errors leave counters unchanged and allow retry", async ({ page }) => {
  const replies = [
    { status: 409, json: { detail: "Transaction ID already exists" } },
    { json: { rows_inserted: -1 } },
    { json: { rows_inserted: 1 } }, // Receipt from the previous API version.
  ];
  await page.route("**/upload-transactions", route => route.fulfill(replies.shift()));
  await page.goto("/data-ops");
  for (const message of [/already exists/i, /receipt/i]) {
    await page.locator('input[type="file"]').setInputFiles(file);
    await expect(page.getByRole("main").getByRole("alert")).toContainText(message);
    await expect(page.getByText("0 successful uploads")).toBeVisible();
    await page.getByRole("button", { name: "Choose another file" }).click();
  }
  await page.locator('input[type="file"]').setInputFiles(file);
  await expect(page.getByRole("status")).toContainText("1 row inserted");
});
