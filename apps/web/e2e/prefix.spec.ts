import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
test.use({ baseURL: process.env.MEDUSA_PREFIX_TEST_URL });
test.skip(
  !process.env.MEDUSA_PREFIX_TEST_URL,
  "Set MEDUSA_PREFIX_TEST_URL to a light-theme instance with web_root=/medusa",
);
test("prefix, light theme, original settings hashes, and navigation survive reload", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/medusa/home/");
  await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  expect(
    await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor),
  ).toBe("rgb(255, 255, 255)");
  await page.getByRole("link", { name: "here", exact: true }).click();
  await expect(page).toHaveURL(/\/medusa\/addShows/);
  await page.goto("/medusa/config/general/#interface");
  await expect(
    page.getByRole("heading", { name: "General Configuration", exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(/\/medusa\/config\/general\/#interface/);
  await expect(page.locator("body")).not.toContainText("Something went wrong");
  expect(errors).toEqual([]);
});
test("light-theme home is accessible", async ({ page }) => {
  await page.goto("/medusa/home/");
  await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(result.violations).toEqual([]);
});
test("authentication prompt retains original controls under a prefix", async ({ page }) => {
  await page.route("**/medusa/token", (route) =>
    route.fulfill({ status: 401, json: { detail: "Unauthorized" } }),
  );
  await page.goto("/medusa/home/");
  await expect(page.getByRole("heading", { name: "Medusa", exact: true })).toBeVisible();
  await expect(page.getByLabel("Remember me")).toBeChecked();
  await expect(page.getByRole("button", { name: "Login", exact: true })).toBeVisible();
});
