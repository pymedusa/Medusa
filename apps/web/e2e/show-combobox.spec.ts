import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const shows = Array.from({ length: 1000 }, (_, index) => ({
  id: { slug: index === 0 ? "tvmaze83" : `tvdb${910000000 + index + 1}` },
  title: `Fixture Show ${String(index + 1).padStart(4, "0")}`,
  indexer: index === 0 ? "tvmaze" : "tvdb",
  network: "BBC",
  status: "Continuing",
  overview: "Fixture description",
  config: {
    paused: true,
    location: `/tv/fixture-${index + 1}`,
    showLists: [index < 500 ? "Series" : "Favorites"],
    qualities: { allowed: [], preferred: [] },
    release: {},
  },
}));
async function fixture(page: Page, mode = "displayShow") {
  const mutations: string[] = [];
  const layout = {
    home: "poster",
    themeName: "dark",
    selectedRootIndex: -1,
    sortArticle: false,
    show: { showListOrder: ["Series", "Favorites"] },
  };
  await page.route("**/token", (route) => route.fulfill({ json: "fixture.access.token" }));
  await page.route("**/api/v2/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.split("/api/v2/")[1];
    if (request.method() !== "GET") {
      mutations.push(path ?? "unknown");
      return route.fulfill({ status: 405, json: { error: "Read-only combobox fixture" } });
    }
    if (path === "series")
      return route.fulfill({ json: url.searchParams.get("page") === "2" ? [] : shows });
    if (path?.startsWith("series/")) {
      const [, slug, action] = path.split("/");
      if (action) return route.fulfill({ json: [] });
      return route.fulfill({ json: shows.find((show) => show.id.slug === slug) });
    }
    if (path === "config")
      return route.fulfill({
        json: { main: { rootDirs: [0, "/tv"] }, layout, system: { schedulers: [] } },
      });
    if (path === "config/layout") return route.fulfill({ json: layout });
    if (path === "config/main") return route.fulfill({ json: { rootDirs: [0, "/tv"] } });
    if (path === "config/system")
      return route.fulfill({ json: { branch: "master", schedulers: [] } });
    if (path === "config/consts")
      return route.fulfill({ json: { qualities: { values: [], presets: [] }, statuses: [] } });
    if (path === "stats/show") return route.fulfill({ json: { stats: [] } });
    if (path === "stats")
      return route.fulfill({
        json: {
          shows: { total: 1000, active: 0 },
          episodes: { total: 0, downloaded: 0, snatched: 0 },
        },
      });
    return route.fulfill({ json: {} });
  });
  await page.route("**/cache/images/**", (route) => route.fulfill({ status: 404 }));
  await page.goto(`${process.env.MEDUSA_DEV_TEST_URL ?? ""}/home/${mode}?showslug=tvmaze83`);
  await expect(page.getByRole("combobox", { name: "Select show", exact: true })).toHaveValue(
    "Fixture Show 0001",
  );
  return mutations;
}

for (const theme of ["dark", "light"]) {
  test(`inline show search preserves compact header and responsive bounds in ${theme}`, async ({
    page,
  }) => {
    await fixture(page);
    await page.evaluate((value) => {
      document.documentElement.dataset.theme = value;
    }, theme);
    const input = page.getByRole("combobox", { name: "Select show", exact: true });
    const actions = page.getByRole("navigation", { name: "Show actions" });
    await expect(input).toHaveCSS("height", "25px");
    await expect(input).toHaveCSS("width", "200px");
    const before = await actions.boundingBox();
    await input.click();
    await input.fill("");
    await expect(page.getByRole("listbox", { name: "Shows" }).getByRole("option")).toHaveCount(
      1000,
    );
    await expect(input).toHaveValue("");
    await expect(input).toHaveAttribute("placeholder", "Fixture Show 0001");
    await expect(page.getByText(/Showing.*of/)).toHaveCount(0);
    expect(await actions.boundingBox()).toEqual(before);
    await expect(page.locator(".show-combobox input")).toHaveCount(1);
    await expect(page.locator(".show-combobox .lucide-search")).toHaveCount(0);
    await input.fill("No matching show");
    await expect(page.getByRole("status").filter({ hasText: "No shows match" })).toBeVisible();
    await input.press("Escape");
    await expect(input).toHaveValue("Fixture Show 0001");
    await expect(input).toBeFocused();
    await input.pressSequentially("Fixture");
    await expect(input).toHaveValue("Fixture");
    const accessibility = await new AxeBuilder({ page }).include(".show-selector").analyze();
    expect(accessibility.violations).toEqual([]);
    await input.press("Tab");
    await expect(actions.getByRole("link", { name: "Edit", exact: true })).toBeFocused();
    await expect(page.getByRole("listbox", { name: "Shows" })).toHaveCount(0);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(input).toHaveCSS("height", "25px");
    await input.click();
    await input.fill("");
    const box = await page.locator(".show-combobox-popup").boundingBox();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(390);
    expect((await input.boundingBox())!.width).toBeLessThanOrEqual(390);
  });
}
for (const mode of ["displayShow", "editShow"]) {
  test(`${mode} searches all 1000 shows and navigates with the original URL`, async ({ page }) => {
    const mutations = await fixture(page, mode);
    const input = page.getByRole("combobox", { name: "Select show", exact: true });
    await input.click();
    await input.pressSequentially("SHOW 1000");
    await expect(page.getByRole("listbox", { name: "Shows" }).getByRole("option")).toHaveCount(1);
    await expect(
      page.getByRole("option", { name: "Fixture Show 1000", exact: true }),
    ).toBeVisible();
    await input.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/home/${mode}\\?showslug=tvdb910001000$`));
    await expect(input).toHaveValue("Fixture Show 1000");
    await expect(page.getByRole("listbox", { name: "Shows" })).toHaveCount(0);
    expect(mutations).toEqual([]);
  });
}

test("all shows are available for scrolling and keyboard selection without typing", async ({
  page,
}) => {
  const mutations = await fixture(page);
  const input = page.getByRole("combobox", { name: "Select show", exact: true });
  await input.click();
  const list = page.getByRole("listbox", { name: "Shows" });
  await expect(list.getByRole("option")).toHaveCount(1000);
  await list.evaluate((element) => {
    element.scrollTop = element.scrollHeight;
  });
  await expect(list.getByRole("option", { name: "Fixture Show 1000", exact: true })).toBeVisible();
  await input.press("End");
  await expect(input).toHaveAttribute("aria-activedescendant", /option-999$/);
  await input.press("Enter");
  await expect(page).toHaveURL(/\/home\/displayShow\?showslug=tvdb910001000$/);
  expect(mutations).toEqual([]);
});
