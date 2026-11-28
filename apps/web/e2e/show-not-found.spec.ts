import { expect, test, type Page } from "@playwright/test";

const unknownSlug = "tvdb999999998";
const documents = ["displayShow", "editShow", "snatchSelection", "testRename"] as const;
const missingCases = [
  { name: "missing", query: "" },
  { name: "empty", query: "?showslug=" },
  { name: "malformed", query: "?showslug=not-a-show" },
  { name: "unknown", query: `?showslug=${unknownSlug}` },
] as const;
function documentUrl(path: string) {
  return `${process.env.MEDUSA_DEV_TEST_URL ?? ""}${path}`;
}

/** Only browser API requests are mocked; document responses exercise the real HTTP server. */
async function mockBrowserApi(page: Page, listedSlug?: string, showStatus = 404) {
  const showRequests: string[] = [];
  const listedShow = {
    id: { slug: listedSlug ?? unknownSlug },
    title: "Unavailable fixture show",
    indexer: "tvdb",
    network: "Test network",
    status: "Continuing",
    config: {
      location: "/tv/fixture",
      paused: true,
      showLists: ["Series"],
      qualities: { allowed: [], preferred: [] },
    },
  };
  await page.route("**/token", (route) => route.fulfill({ json: "fixture.access.token" }));
  await page.route("**/api/v2/**", (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.split("/api/v2/")[1];
    if (request.method() !== "GET")
      return route.fulfill({ status: 405, json: { error: "Read-only 404 fixture" } });
    if (path === "series") return route.fulfill({ json: listedSlug ? [listedShow] : [] });
    if (path?.startsWith("series/")) {
      showRequests.push(request.url());
      return route.fulfill({
        status: showStatus,
        json: {
          error: showStatus === 404 ? "Fixture show does not exist" : "Fixture server unavailable",
        },
      });
    }
    if (path === "config/layout")
      return route.fulfill({
        json: {
          home: "poster",
          posterSortdir: 1,
          posterSortby: "name",
          selectedRootIndex: -1,
          show: { showListOrder: ["Series"] },
        },
      });
    if (path === "config/main") return route.fulfill({ json: { rootDirs: [0, "/tv"] } });
    if (path === "config/system")
      return route.fulfill({ json: { branch: "master", schedulers: [] } });
    if (path === "config/consts") return route.fulfill({ json: { qualities: { values: [] } } });
    if (path === "stats/show") return route.fulfill({ json: { stats: [] } });
    if (path === "stats")
      return route.fulfill({
        json: {
          shows: { total: listedSlug ? 1 : 0, active: 0 },
          episodes: { total: 0, downloaded: 0, snatched: 0 },
        },
      });
    return route.fulfill({ status: 404, json: { error: "Unknown fixture endpoint" } });
  });
  return showRequests;
}
async function expectNotFound(page: Page) {
  await expect(page.getByRole("heading", { name: "Page not found", exact: true })).toBeVisible();
  await expect(page.getByText("404", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Return to library", exact: true })).toHaveAttribute(
    "href",
    "/home/",
  );
  await expect(
    page.getByRole("heading", { name: "Something went wrong", exact: true }),
  ).toHaveCount(0);
}

for (const document of documents) {
  for (const invalid of missingCases) {
    test(`${document}: ${invalid.name} show returns an HTTP 404 document and the not-found page`, async ({
      page,
    }) => {
      const showRequests = await mockBrowserApi(page);
      const response = await page.goto(documentUrl(`/home/${document}${invalid.query}`));
      expect(response?.status()).toBe(404);
      expect(response?.headers()["content-type"]).toContain("text/html");
      const html = await response!.text();
      expect(html).toContain("<html");
      if (process.env.MEDUSA_DEV_TEST_URL) expect(html).toContain("/@vite/client");
      await expectNotFound(page);
      if (invalid.name === "unknown") {
        expect(
          showRequests.some((url) => new URL(url).pathname.endsWith(`/series/${unknownSlug}`)),
        ).toBe(true);
      } else {
        expect(showRequests).toEqual([]);
      }
    });
  }
}

test("trailing-slash show documents reject ambiguous duplicate identifiers", async ({ page }) => {
  await mockBrowserApi(page);
  const response = await page.goto(
    documentUrl(`/home/displayShow/?showslug=${unknownSlug}&showslug=tvmaze83`),
  );
  expect(response?.status()).toBe(404);
  await expectNotFound(page);
});

for (const slug of ["not-a-show", unknownSlug]) {
  test(`client-side navigation to ${slug} renders not found without requesting another document`, async ({
    page,
  }) => {
    await mockBrowserApi(page, slug);
    const response = await page.goto(documentUrl("/home/"));
    expect(response?.status()).toBe(200);
    const link = page.getByRole("link", { name: /Unavailable fixture show/ });
    await expect(link).toBeVisible();
    const documentsRequested: string[] = [];
    page.on("request", (request) => {
      if (request.resourceType() === "document") documentsRequested.push(request.url());
    });
    await link.click();
    await expect(page).toHaveURL(new RegExp(`/home/displayShow\\?showslug=${slug}$`));
    await expectNotFound(page);
    expect(documentsRequested).toEqual([]);
  });
}

test("an API 500 remains a server error instead of becoming a show 404", async ({ page }) => {
  await mockBrowserApi(page, unknownSlug, 500);
  await page.goto(documentUrl("/home/"));
  await page.getByRole("link", { name: /Unavailable fixture show/ }).click();
  await expect(
    page.getByRole("heading", { name: "Something went wrong", exact: true }),
  ).toBeVisible({ timeout: 15000 });
  await expect(page.getByRole("alert")).toContainText("Fixture server unavailable");
  await expect(page.getByRole("heading", { name: "Page not found", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Try again", exact: true })).toBeVisible();
});

test("the known benchmark show remains a real HTTP 200 document", async ({ page }) => {
  test.skip(
    !process.env.MEDUSA_BENCHMARK_TEST_URL,
    "Set MEDUSA_BENCHMARK_TEST_URL to the isolated benchmark containing tvmaze83",
  );
  const response = await page.goto(
    `${process.env.MEDUSA_BENCHMARK_TEST_URL}/home/displayShow?showslug=tvmaze83`,
  );
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", { name: "The Simpsons", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page not found", exact: true })).toHaveCount(0);
});
