import { expect, test, type Locator, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";

const showCount = 1000;
const firstId = 910000001;
const posterPath = fileURLToPath(
  new URL("../../../themes/dark/assets/img/poster-dark.jpg", import.meta.url),
);
type Layout = "poster" | "small" | "banner" | "simple";
const records = Array.from({ length: showCount }, (_, index) => ({
  id: { slug: `tvdb${firstId + index}`, tvdb: firstId + index },
  title: `Virtual Show ${String(index + 1).padStart(4, "0")}`,
  indexer: "tvdb",
  network: index % 2 ? "BBC One" : "HBO",
  status: "Continuing",
  nextAirDate: "2026-12-01T20:00:00+00:00",
  prevAirDate: "2026-11-24T20:00:00+00:00",
  xemNumbering: [],
  externals: {},
  config: {
    location: `/tv/virtual-show-${index + 1}`,
    showLists: ["Series"],
    paused: true,
    qualities: { allowed: [4], preferred: [] },
  },
}));

async function mockLibrary(page: Page, initialLayout: Layout) {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.addInitScript(() => localStorage.setItem("posterSize", "188"));
  await page.route("**/token", (route) => route.fulfill({ json: "benchmark.test.token" }));
  const layout: Record<string, unknown> = {
    home: initialLayout,
    posterSortdir: 1,
    posterSortby: "name",
    selectedRootIndex: -1,
    splitHomeInTabs: false,
    show: { showListOrder: ["Series"] },
    dateStyle: "%Y-%m-%d",
    timeStyle: "%H:%M:%S",
  };
  await page.route("**/api/v2/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.split("/api/v2/")[1];
    if (path === "config/main" && request.method() === "PATCH") {
      Object.assign(layout, request.postDataJSON().layout ?? {});
      return route.fulfill({ json: {} });
    }
    if (request.method() !== "GET")
      return route.fulfill({ status: 405, json: { error: "Read-only browser fixture" } });
    if (path === "series")
      return route.fulfill({ json: url.searchParams.get("page") === "2" ? [] : records });
    if (path === "config/layout") return route.fulfill({ json: layout });
    if (path === "config/main") return route.fulfill({ json: { rootDirs: [0, "/tv"] } });
    if (path === "config/consts")
      return route.fulfill({ json: { qualities: { values: [{ value: 4, name: "HDTV" }] } } });
    if (path === "config/system")
      return route.fulfill({
        json: { branch: "master", schedulers: [], memoryUsage: "Benchmark fixture" },
      });
    if (path === "stats")
      return route.fulfill({
        json: {
          shows: { total: showCount, active: 0 },
          episodes: { total: showCount * 40, downloaded: 0, snatched: 0 },
        },
      });
    if (path === "stats/show")
      return route.fulfill({
        json: {
          stats: records.map((show, index) => ({
            indexerId: 1,
            seriesId: show.id.tvdb,
            epTotal: 40,
            epDownloaded: index % 40,
            epSnatched: 0,
            seriesSize: (index + 1) * 1024 ** 3,
          })),
        },
      });
    return route.fulfill({ status: 404, json: { error: `Unexpected fixture endpoint: ${path}` } });
  });
  await page.route("**/cache/images/**", (route) =>
    route.fulfill({ path: posterPath, contentType: "image/jpeg" }),
  );
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`${process.env.MEDUSA_DEV_TEST_URL ?? ""}/home/`);
  await expect(page.getByLabel("Layout", { exact: true })).toHaveValue(initialLayout);
  return errors;
}
function surface(page: Page, layout: Layout) {
  return page.locator(
    layout === "poster"
      ? ".legacy-poster-grid[data-library-show-count]"
      : ".legacy-library-table table[data-library-show-count]",
  );
}
function renderedRows(page: Page, layout: Layout) {
  return page.locator(
    layout === "poster"
      ? ".legacy-poster-grid article[data-index]"
      : ".legacy-library-table tbody tr[data-index]",
  );
}
function showLinks(page: Page, layout: Layout) {
  return page.locator(
    `${layout === "poster" ? ".legacy-poster-grid" : ".legacy-library-table tbody"} a[href^="/home/displayShow?showslug=tvdb"]`,
  );
}
function showLink(page: Page, index: number) {
  return page.locator(`#home a[href="/home/displayShow?showslug=tvdb${firstId + index}"]`);
}
async function expectBoundedRows(rows: Locator, maximum = 200) {
  await expect.poll(() => rows.count()).toBeGreaterThan(0);
  await expect.poll(() => rows.count()).toBeLessThan(maximum);
}
async function expectVisibleRows(rows: Locator) {
  await expect
    .poll(() =>
      rows.evaluateAll((elements) =>
        elements.some((element) => {
          const rect = element.getBoundingClientRect();
          return rect.height > 0 && rect.bottom > 54 && rect.top < window.innerHeight;
        }),
      ),
    )
    .toBe(true);
}
async function scrollToLast(page: Page, layout: Layout) {
  await expect
    .poll(async () => {
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
      return showLink(page, showCount - 1).isVisible();
    })
    .toBe(true);
  await expectVisibleRows(renderedRows(page, layout));
  await expectBoundedRows(renderedRows(page, layout));
}

for (const layout of ["poster", "small", "banner", "simple"] as const) {
  test(`${layout}: a thousand shows stay bounded while scrolling, filtering and restoring`, async ({
    page,
  }) => {
    const errors = await mockLibrary(page, layout);
    await expect(surface(page, layout)).toHaveAttribute(
      "data-library-show-count",
      String(showCount),
    );
    await expectBoundedRows(renderedRows(page, layout));
    await expect(showLink(page, 0)).toBeVisible();
    await expect(showLink(page, showCount - 1)).toHaveCount(0);
    if (layout !== "poster")
      await expect(surface(page, layout)).toHaveAttribute("aria-rowcount", "1002");

    for (const fraction of [0.25, 0.5, 0.75]) {
      await page.evaluate(
        (value) =>
          window.scrollTo(0, (document.documentElement.scrollHeight - window.innerHeight) * value),
        fraction,
      );
      await expectVisibleRows(renderedRows(page, layout));
      await expectBoundedRows(renderedRows(page, layout));
    }
    await scrollToLast(page, layout);
    const filter = page.getByLabel("Filter Show Name", { exact: true });
    await filter.fill("Virtual Show 0420");
    await expect(showLinks(page, layout)).toHaveCount(1);
    await expect(showLink(page, 419)).toBeVisible();
    await filter.clear();
    await expect(surface(page, layout)).toHaveAttribute(
      "data-library-show-count",
      String(showCount),
    );
    await expectBoundedRows(renderedRows(page, layout));
    await scrollToLast(page, layout);

    if (layout !== "poster") {
      await page
        .locator(".legacy-library-table thead")
        .getByRole("button", { name: "Show", exact: true })
        .click();
      await expect(page.getByRole("columnheader", { name: "Show", exact: true })).toHaveAttribute(
        "aria-sort",
        "descending",
      );
      await expect
        .poll(() => showLinks(page, layout).first().getAttribute("href"))
        .toBe(`/home/displayShow?showslug=tvdb${firstId + showCount - 1}`);
      await expectBoundedRows(renderedRows(page, layout));
    }
    expect(errors).toEqual([]);
  });
}

test("poster virtualization remeasures at slider endpoints and narrow viewport widths", async ({
  page,
}) => {
  const errors = await mockLibrary(page, "poster");
  const slider = page.getByLabel("Poster Size", { exact: true });
  await expect(surface(page, "poster")).toHaveAttribute(
    "data-library-show-count",
    String(showCount),
  );
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 800 });
    for (const [key, size] of [
      ["Home", 75],
      ["End", 250],
    ] as const) {
      await slider.focus();
      await slider.press(key);
      await expect(slider).toHaveValue(String(size));
      const gridWidth = (await surface(page, "poster").boundingBox())!.width;
      // Preserve the existing mobile rule: posters occupy no more than half the grid.
      const expectedWidth = width < 768 ? Math.min(size, (gridWidth - 14) / 2) : size;
      await expect
        .poll(async () => {
          const box = await renderedRows(page, "poster").first().boundingBox();
          return Math.round(box?.width ?? 0);
        })
        .toBe(Math.round(expectedWidth));
      await expectBoundedRows(renderedRows(page, "poster"), 500);
      await expect
        .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
        .toBe(true);
      await expect
        .poll(async () => {
          await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
          return showLink(page, showCount - 1).isVisible();
        })
        .toBe(true);
      await expectVisibleRows(renderedRows(page, "poster"));
    }
  }
  expect(errors).toEqual([]);
});

test("keyboard Tab continues across a virtual poster boundary", async ({ page }) => {
  const errors = await mockLibrary(page, "poster");
  await expect(surface(page, "poster")).toHaveAttribute(
    "data-library-show-count",
    String(showCount),
  );
  await expectBoundedRows(renderedRows(page, "poster"));
  const initialLastIndex = Number(
    await renderedRows(page, "poster").last().getAttribute("data-index"),
  );
  expect(initialLastIndex).toBeLessThan(200);
  await showLink(page, 0).focus();
  for (let index = 1; index <= initialLastIndex + 3; index++) {
    await page.keyboard.press("Tab");
    await expect
      .poll(() => page.evaluate(() => document.activeElement?.getAttribute("href")))
      .toBe(`/home/displayShow?showslug=tvdb${firstId + index}`);
  }
  await expectVisibleRows(renderedRows(page, "poster"));
  await expectBoundedRows(renderedRows(page, "poster"));
  expect(errors).toEqual([]);
});
