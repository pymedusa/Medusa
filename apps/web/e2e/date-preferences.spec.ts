import { expect, test, type Page } from "@playwright/test";

const nextAirDate = "2026-01-02T05:04:05+02:00";
const actionDate = "2026-01-01T05:04:05+02:00";
async function fixture(page: Page) {
  const patches: Record<string, unknown>[] = [];
  const layout: Record<string, unknown> = {
    home: "simple",
    history: "detailed",
    posterSortdir: 1,
    posterSortby: "name",
    selectedRootIndex: -1,
    show: { showListOrder: ["Series"] },
    dateStyle: "%d/%m/%Y",
    timeStyle: "%H:%M:%S",
    fuzzyDating: false,
    trimZero: false,
    timezoneDisplay: "network",
    themeName: "dark",
  };
  const main = {
    rootDirs: [0, "/tv"],
    randomShowSlug: "tvdb910000001",
    webInterface: {},
    showDefaults: { quality: 3 },
    datePresets: ["%d/%m/%Y", "%Y-%m-%d"],
    timePresets: ["%H:%M:%S", "%I:%M:%S %p"],
  };
  const show = {
    id: { slug: "tvdb910000001", tvdb: 910000001 },
    title: "Date Preferences Fixture",
    indexer: "tvdb",
    network: "BBC",
    status: "Continuing",
    nextAirDate,
    prevAirDate: actionDate,
    config: {
      paused: true,
      location: "/tv/fixture",
      showLists: ["Series"],
      qualities: { allowed: [], preferred: [] },
    },
  };
  await page.clock.setFixedTime(new Date("2026-01-02T01:04:05Z"));
  await page.route("**/token", (route) => route.fulfill({ json: "fixture.access.token" }));
  await page.route("**/api/v2/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.split("/api/v2/")[1];
    if (path === "config/main" && request.method() === "PATCH") {
      const body = request.postDataJSON() as Record<string, unknown>;
      patches.push(body);
      Object.assign(layout, body.layout ?? {});
      return route.fulfill({ json: {} });
    }
    if (request.method() !== "GET")
      return route.fulfill({ status: 405, json: { error: "Mutations must be mocked explicitly" } });
    if (path === "config")
      return route.fulfill({ json: { main, layout, system: { schedulers: [] } } });
    if (path === "config/main") return route.fulfill({ json: main });
    if (path === "config/layout") return route.fulfill({ json: layout });
    if (path === "config/consts")
      return route.fulfill({ json: { qualities: { values: [], presets: [] } } });
    if (path === "config/system")
      return route.fulfill({ json: { branch: "master", schedulers: [] } });
    if (path === "series") return route.fulfill({ json: [show] });
    if (path === "history")
      return route.fulfill({
        json: [
          {
            id: 1,
            actionDate,
            episodeTitle: "Fixture episode",
            statusName: "Downloaded",
            resource: "Fixture release",
            provider: { name: "Fixture provider" },
          },
        ],
      });
    if (path === "stats/show") return route.fulfill({ json: { stats: [] } });
    if (path === "stats")
      return route.fulfill({
        json: {
          shows: { total: 1, active: 0 },
          episodes: { total: 1, downloaded: 0, snatched: 0 },
        },
      });
    return route.fulfill({ json: {} });
  });
  await page.route("**/cache/images/**", (route) => route.fulfill({ status: 404 }));
  await page.goto(`${process.env.MEDUSA_DEV_TEST_URL ?? ""}/home/`);
  await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
  return patches;
}
async function settings(page: Page) {
  await page.locator(".app-header summary").filter({ hasText: "Config" }).click();
  await page.locator(".app-header").getByRole("link", { name: "General", exact: true }).click();
  await page.locator(".config-tabs").getByRole("link", { name: "Interface", exact: true }).click();
  await expect(page.getByLabel("Display fuzzy dates", { exact: true })).toBeVisible();
}
async function save(page: Page) {
  await page
    .locator("#config-content > div:not([hidden])")
    .getByRole("button", { name: "Save Changes", exact: true })
    .first()
    .click();
  await expect(page.getByText("Settings saved.", { exact: true })).toBeVisible();
}
async function choose(page: Page, label: string, value: string) {
  const input = page.getByLabel(label, { exact: true });
  if (await input.evaluate((element) => element.tagName === "SELECT"))
    await input.selectOption(value);
  else await input.fill(value);
}
const nextDate = (page: Page) =>
  page.locator('.legacy-library-table td[data-column="Next Ep"] time').first();
const historyDate = (page: Page) => page.locator("table tbody tr td:first-child time").first();

test("saving fuzzy dates updates already-cached library and history dates without a document reload", async ({
  page,
}) => {
  const patches = await fixture(page);
  await expect(nextDate(page)).toHaveText("02/01/2026 05:04");
  await page.locator(".main-nav").getByRole("link", { name: "History", exact: true }).click();
  await expect(historyDate(page)).toHaveText("01/01/2026 05:04:05");
  const documents: string[] = [];
  page.on("request", (request) => {
    if (request.resourceType() === "document") documents.push(request.url());
  });
  await settings(page);
  await page.getByLabel("Display fuzzy dates", { exact: true }).check();
  await save(page);
  expect(patches).toEqual([{ layout: { fuzzyDating: true } }]);
  await page.locator(".navbar-brand").click();
  await expect(nextDate(page)).toHaveText("in 2 hours");
  await expect(nextDate(page)).toHaveAttribute("title", "02/01/2026 05:04:05");
  await page.locator(".main-nav").getByRole("link", { name: "History", exact: true }).click();
  await expect(historyDate(page)).toContainText("ago");
  await expect(historyDate(page)).toHaveAttribute("title", "01/01/2026 05:04:05");
  expect(documents).toEqual([]);
  await settings(page);
  await expect(page.getByLabel("Display fuzzy dates", { exact: true })).toBeChecked();
  await page.getByLabel("Display fuzzy dates", { exact: true }).uncheck();
  await save(page);
  await page.locator(".navbar-brand").click();
  await expect(nextDate(page)).toHaveText("02/01/2026 05:04");
});

test("date/time presets and zero trimming apply to library and history after settings save", async ({
  page,
}) => {
  const patches = await fixture(page);
  await expect(nextDate(page)).toHaveText("02/01/2026 05:04");
  await settings(page);
  await choose(page, "Date style", "%Y-%m-%d");
  await choose(page, "Time style", "%I:%M:%S %p");
  await page.getByLabel("Trim zero padding", { exact: true }).check();
  await save(page);
  expect(patches).toEqual([
    { layout: { dateStyle: "%Y-%m-%d", timeStyle: "%I:%M:%S %p", trimZero: true } },
  ]);
  await page.locator(".navbar-brand").click();
  await expect(nextDate(page)).toHaveText("2026-01-2 5:04 AM");
  await expect(nextDate(page)).toHaveAttribute("title", "2026-01-2 5:04:05 AM");
  await page.locator(".main-nav").getByRole("link", { name: "History", exact: true }).click();
  await expect(historyDate(page)).toHaveText("2026-01-1 5:04:05 AM");
  await settings(page);
  await expect(page.getByLabel("Date style", { exact: true })).toHaveValue("%Y-%m-%d");
  await expect(page.getByLabel("Time style", { exact: true })).toHaveValue("%I:%M:%S %p");
  await expect(page.getByLabel("Trim zero padding", { exact: true })).toBeChecked();
});

test("saved wide layout and background artwork preferences change the page and can be disabled", async ({
  page,
}) => {
  await fixture(page);
  await page.route("**/*.fanart.jpg", (route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720"><rect width="1280" height="720" fill="green"/></svg>',
    }),
  );
  const originalWidth = (await page.locator("main.page").boundingBox())!.width;
  await expect(page.locator(".fanart-background")).toHaveCount(0);
  await settings(page);
  await page.getByLabel("Use wider layout", { exact: true }).check();
  await page.getByLabel("Show fanart in the background", { exact: true }).check();
  await page.getByLabel("Fanart transparency", { exact: true }).fill("0.6");
  await save(page);
  await page.locator(".navbar-brand").click();
  await expect(page.locator(".app-shell")).toHaveClass(/wide-layout/);
  await expect(page.locator("main.page")).toHaveCSS("width", `${page.viewportSize()!.width}px`);
  expect((await page.locator("main.page").boundingBox())!.width).toBeGreaterThan(originalWidth);
  await expect(page.locator(".fanart-background img")).toHaveAttribute(
    "src",
    "/cache/images/tvdb/910000001.fanart.jpg",
  );
  await expect(page.locator(".fanart-background")).toHaveCSS("opacity", "0.6");
  await expect(page.locator(".fanart-background")).toHaveCSS("pointer-events", "none");
  await settings(page);
  await page.getByLabel("Use wider layout", { exact: true }).uncheck();
  await page.getByLabel("Show fanart in the background", { exact: true }).uncheck();
  await save(page);
  await page.locator(".navbar-brand").click();
  await expect(page.locator(".fanart-background")).toHaveCount(0);
  await expect(page.locator(".app-shell")).not.toHaveClass(/wide-layout/);
  expect((await page.locator("main.page").boundingBox())!.width).toBe(originalWidth);
});
