import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("original settings hashes preserve drafts and saved theme changes apply", async ({ page }) => {
  const configuration = {
    main: { launchBrowser: false, defaultPage: "home" },
    layout: { themeName: "dark" },
  };
  await page.route("**/api/v2/config", (route) => route.fulfill({ json: configuration }));
  await page.route("**/api/v2/config/main", async (route) => {
    const body = route.request().postDataJSON();
    if (body.layout?.themeName) configuration.layout.themeName = body.layout.themeName;
    await route.fulfill({ json: body });
  });
  await page.goto("/config/general/#misc");
  await expect(page.getByRole("heading", { name: "General Configuration" })).toBeVisible();
  await expect(page.getByRole("main")).toHaveCount(1);
  await page.getByLabel("Initial page", { exact: true }).selectOption("history");
  await page.getByRole("link", { name: "Interface", exact: true }).click();
  await expect(page).toHaveURL(/\/config\/general\/#interface$/);
  await page.getByLabel("Theme", { exact: true }).selectOption("light");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("link", { name: "Misc", exact: true }).click();
  await expect(page.getByLabel("Initial page", { exact: true })).toHaveValue("history");
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations).toEqual([]);
});
