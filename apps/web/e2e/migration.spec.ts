import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const show = {
  id: { slug: "tvdb123", tvdb: 123 },
  title: "Example Show",
  indexer: "TVDB",
  network: "Example network",
  status: "Continuing",
  plot: "Example description",
  config: {
    paused: false,
    qualities: { allowed: [1], preferred: [] },
    release: {},
    location: "/tv/example",
    language: "en",
  },
  genres: ["Drama"],
};
test("original library URL, controls, show query links and browser history", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/api/v2/series**", (route) => {
    const url = new URL(route.request().url());
    const body = url.pathname.endsWith("/episodes")
      ? []
      : url.pathname.endsWith("/tvdb123")
        ? show
        : [show];
    return route.fulfill({ json: body });
  });
  await page.goto("/home/");
  await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
  await expect(page.getByLabel("Layout", { exact: true })).toHaveValue("poster");
  await page
    .getByRole("link", { name: /Example Show/ })
    .first()
    .click();
  await expect(page).toHaveURL(/\/home\/displayShow\?showslug=tvdb123/);
  await expect(page.getByRole("heading", { name: "Example Show", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Example Show", exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});
test("desktop header and empty library retain original structure", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/home/");
  await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
  await expect(page.locator(".sidebar")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Open TanStack Devtools", exact: true }),
  ).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Medusa", exact: true })).toBeVisible();
  await expect(page.locator("body")).toContainText("Please add a show here to get started");
  const metrics = await page.locator(".page").boundingBox();
  expect(metrics!.x).toBeGreaterThan(100);
  expect(
    await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor),
  ).toBe("rgb(34, 34, 34)");
});
for (const width of [390, 820, 1440])
  test(`accessible layout at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/home/");
    await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
    if (width === 390) {
      await page.getByRole("button", { name: "Toggle navigation" }).click();
      await expect(page.getByRole("navigation", { name: "Main navigation" })).toBeVisible();
    }
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(results.violations).toEqual([]);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
  });
test("old configuration and management paths load directly", async ({ page }) => {
  for (const path of [
    "/config/",
    "/config/general/",
    "/config/postProcessing/",
    "/manage/changeIndexer/",
    "/manage/manageSearches/",
    "/errorlogs/viewlog/",
    "/home/status/",
  ]) {
    await page.goto(path);
    await expect(page.locator("h1").first()).toBeVisible();
    await expect(page.locator("body")).not.toContainText("Page not found");
    await expect(page.locator("body")).not.toContainText("Something went wrong");
  }
});
