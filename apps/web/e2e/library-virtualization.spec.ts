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

async function mockLibrary(
  page: Page,
  initialLayout: Layout,
  fixtureRecords = records,
  preferences = {},
) {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  // Vite's public HTTPS origin is not resolvable in every test browser. Use the identical local font.
  await page.route("**/src/assets/open-sans-*.ttf", (route) =>
    route.fulfill({
      path: fileURLToPath(
        new URL(
          `../src/assets/${new URL(route.request().url()).pathname.split("/").pop()}`,
          import.meta.url,
        ),
      ),
      contentType: "font/ttf",
    }),
  );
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
    ...preferences,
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
      return route.fulfill({ json: url.searchParams.get("page") === "2" ? [] : fixtureRecords });
    if (path === "config/layout") return route.fulfill({ json: layout });
    if (path === "config/main") return route.fulfill({ json: { rootDirs: [0, "/tv"] } });
    if (path === "config/consts")
      return route.fulfill({
        json: {
          qualities: {
            values: [
              { value: 4, name: "HDTV" },
              { value: 1, name: "SDTV" },
              { value: 2, name: "SD DVD" },
              { value: 32, name: "1080p BluRay" },
            ],
          },
        },
      });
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
          stats: fixtureRecords.map((show, index) => ({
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
  await page.route("**/images/network/nbc.png", (route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="1000"><rect width="1000" height="1000" fill="orange"/></svg>',
    }),
  );
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`${process.env.MEDUSA_DEV_TEST_URL ?? ""}/home/`);
  await expect(page.getByLabel("Layout", { exact: true })).toHaveValue(initialLayout);
  await page.evaluate(() => document.fonts.load('13px "Open Sans"').then(() => undefined));
  return errors;
}

for (const layout of ["small", "banner", "simple"] as const) {
  test(`${layout}: long formatted dates and multiple qualities fit without wrapping or clipping`, async ({
    page,
  }) => {
    const shows = records.map((show) => ({
      ...show,
      config: { ...show.config, qualities: { allowed: [1, 2, 4, 32], preferred: [] } },
    }));
    await mockLibrary(page, layout, shows, { dateStyle: "%A, %d %B %Y", timeStyle: "%I:%M:%S %p" });
    const table = surface(page, layout);
    await expect(table.locator('td[data-column="Quality"]').first()).toHaveText(
      "SDTV, SD DVD, HDTV, 1080p BluRay",
    );
    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: 800 });
      for (const column of ["Next Ep", "Prev Ep", "Quality", "Indexer", "Status", "Size"]) {
        const cell = table.locator(`td[data-column="${column}"]`).first();
        await expect(cell).toHaveCSS("white-space", "nowrap");
        await expect
          .poll(() =>
            cell.evaluate((element) => {
              const range = document.createRange();
              range.selectNodeContents(element);
              return (
                range.getBoundingClientRect().width <= element.clientWidth - 10 &&
                element.scrollWidth <= element.clientWidth
              );
            }),
          )
          .toBe(true);
      }
    }
  });
}

const variedRecords = records.map((show, index) => ({
  ...show,
  network: "NBC",
  title: `${show.title}${index < 100 ? "" : " with a much longer title that must remain within its reserved column"}`,
  nextAirDate: index < 100 ? "" : show.nextAirDate,
  prevAirDate: index < 100 ? "" : show.prevAirDate,
}));
async function expectNetworkLogoBounds(page: Page) {
  const logo = page.locator("#home .show-network-image").first();
  await expect(logo).toHaveAttribute("alt", "NBC");
  const bounds = await logo.boundingBox();
  expect(bounds?.width).toBe(54);
  expect(bounds?.height).toBe(27);
  await expect(logo).toHaveCSS("object-fit", "contain");
}
async function columnWidths(table: Locator) {
  return table
    .locator("thead tr")
    .first()
    .locator("th")
    .evaluateAll((cells) =>
      cells.map((cell) => Math.round(cell.getBoundingClientRect().width * 100) / 100),
    );
}
for (const layout of ["small", "banner", "simple"] as const) {
  test(`${layout}: column widths stay stable when dates, titles and logos enter the virtual window`, async ({
    page,
  }) => {
    const errors = await mockLibrary(page, layout, variedRecords);
    const table = surface(page, layout);
    await expect(table).toHaveAttribute("data-library-show-count", String(showCount));
    await expect(showLink(page, 0)).toBeVisible();
    await expectNetworkLogoBounds(page);
    const initial = await columnWidths(table);
    await scrollToLast(page, layout);
    await expect.poll(() => columnWidths(table)).toEqual(initial);
    await expectNetworkLogoBounds(page);
    await table.getByRole("button", { name: "Show", exact: true }).click();
    await expect(page.getByRole("columnheader", { name: "Show", exact: true })).toHaveAttribute(
      "aria-sort",
      "descending",
    );
    await expect.poll(() => columnWidths(table)).toEqual(initial);
    await page.getByLabel("Filter Show Name", { exact: true }).fill("Virtual Show 0420");
    await expect(table).toHaveAttribute("data-library-show-count", "1");
    await expect.poll(() => columnWidths(table)).toEqual(initial);
    await page.getByLabel("Filter Show Name", { exact: true }).clear();
    await expect(table).toHaveAttribute("data-library-show-count", String(showCount));
    await expect.poll(() => columnWidths(table)).toEqual(initial);
    await page.getByText("Columns", { exact: true }).click();
    await page.getByRole("checkbox", { name: "Network", exact: true }).uncheck();
    await expect(table.locator('col[data-column="Network"]')).toHaveCount(0);
    await page.getByRole("checkbox", { name: "Network", exact: true }).check();
    await expect.poll(() => columnWidths(table)).toEqual(initial);
    await page.setViewportSize({ width: 390, height: 800 });
    await expect.poll(() => columnWidths(table)).toEqual(initial);
    await expect
      .poll(() =>
        page
          .locator(".legacy-library-table")
          .evaluate((element) => element.scrollWidth > element.clientWidth),
      )
      .toBe(true);
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
      .toBe(true);
    if (layout === "banner") {
      await table.getByRole("button", { name: "Show", exact: true }).click();
      await expect(table.getByRole("columnheader", { name: "Show", exact: true })).toHaveAttribute(
        "aria-sort",
        "ascending",
      );
      for (const width of [390, 1280, 1920]) {
        await page.setViewportSize({ width, height: 800 });
        await expect.poll(() => columnWidths(table)).toEqual(initial);
        await scrollToLast(page, layout);
        const image = table
          .locator('tbody tr[data-index] td[data-column="Show"] .show-poster')
          .first();
        await expect(image).toHaveCSS("width", "350px");
        const imageBounds = await image.boundingBox();
        const headerBounds = await table
          .getByRole("columnheader", { name: "Show", exact: true })
          .boundingBox();
        expect(headerBounds!.width - imageBounds!.width).toBeGreaterThanOrEqual(10);
        expect(headerBounds!.width - imageBounds!.width).toBeLessThanOrEqual(12);
      }
    }
    expect(errors).toEqual([]);
  });
}
test("poster network logos retain their intended dimensions for oversized source images", async ({
  page,
}) => {
  await mockLibrary(page, "poster", variedRecords);
  await expect(surface(page, "poster")).toHaveAttribute(
    "data-library-show-count",
    String(showCount),
  );
  await expectNetworkLogoBounds(page);
});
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
      await page.evaluate(() => window.scrollTo(0, 0));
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
