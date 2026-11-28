import { expect, test, type Page } from "@playwright/test";
async function fixture(page: Page, theme: string) {
  const writes: unknown[] = [];
  const show = {
    id: { slug: "tvmaze83" },
    title: "Example Show",
    indexer: "tvmaze",
    language: "en",
    config: {
      location: "/tv/Example",
      qualities: { allowed: [1, 2], preferred: [] },
      defaultEpisodeStatus: "Skipped",
      seasonFolders: true,
      paused: true,
      showLists: ["series"],
      release: { requiredWords: [], ignoredWords: [] },
    },
  };
  const config = {
    main: { rootDirs: [0, "/tv"], showDefaults: { showLists: ["series"] } },
    anime: { autoAnimeToList: true, showlistDefaultAnime: ["anime"] },
    indexers: { main: { validLanguages: ["en", "fr"] } },
    layout: { themeName: theme, show: { showListOrder: ["series", "anime", "favorites"] } },
    system: { schedulers: [] },
  };
  const constants = {
    qualities: {
      values: [
        { value: 1, name: "SDTV" },
        { value: 2, name: "SD DVD" },
        { value: 4, name: "HDTV" },
      ],
      presets: [
        { value: 3, name: "SD" },
        { value: 4, name: "HD" },
      ],
    },
    statuses: [],
  };
  await page.route("**/token", (route) => route.fulfill({ body: "fixture.access.token" }));
  await page.route("**/api/v2/**", (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.split("/api/v2/")[1];
    if (request.method() !== "GET") {
      writes.push(JSON.parse(request.postData() ?? "{}"));
      return route.fulfill({ json: {} });
    }
    if (path === "series") return route.fulfill({ json: [show] });
    if (path === "series/tvmaze83") return route.fulfill({ json: show });
    if (path?.endsWith("/backlogged")) return route.fulfill({ json: { existing: 4, new: 4 } });
    if (path === "config") return route.fulfill({ json: config });
    if (path === "config/consts") return route.fulfill({ json: constants });
    if (path?.startsWith("config/"))
      return route.fulfill({ json: config[path.split("/")[1] as keyof typeof config] ?? {} });
    if (path === "stats/show") return route.fulfill({ json: { stats: [] } });
    if (path === "stats")
      return route.fulfill({
        json: {
          shows: { total: 1, active: 0 },
          episodes: { total: 0, downloaded: 0, snatched: 0 },
        },
      });
    return route.fulfill({ json: [] });
  });
  await page.route("**/cache/images/**", (route) => route.fulfill({ status: 404 }));
  await page.goto(`${process.env.MEDUSA_DEV_TEST_URL ?? ""}/home/editShow?showslug=tvmaze83`);
  await expect(page.getByRole("heading", { name: "Main Settings" })).toBeVisible();
  await page.evaluate((value) => {
    document.documentElement.dataset.theme = value;
  }, theme);
  return writes;
}
for (const theme of ["dark", "light"])
  for (const width of [1280, 390])
    test(`original edit-show controls and aligned panels in ${theme} at ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      const writes = await fixture(page, theme);
      await expect(page.getByLabel("Quality preset")).toHaveValue("3");
      await expect(page.getByLabel("Quality preset")).toHaveCSS("height", "30px");
      await expect(page.getByLabel("Info Language")).toHaveValue("en");
      await expect(page.getByLabel("Paused", { exact: true })).toHaveCSS("width", "45px");
      await expect(page.getByLabel("Paused", { exact: true })).toHaveCSS("height", "22px");
      await expect(page.getByRole("heading", { name: "Main Settings" })).toHaveCSS(
        "font-size",
        "24px",
      );
      await expect(page.getByRole("tabpanel", { name: "Main", exact: true })).toHaveCSS(
        "background-color",
        theme === "dark" ? "rgb(61, 61, 61)" : "rgb(247, 247, 247)",
      );
      await page.getByRole("tab", { name: "Advanced", exact: true }).click();
      await expect(page.getByLabel("Airdate offset", { exact: true })).toHaveCSS("width", "75px");
      await expect(page.getByText("This only applies to daily searches.")).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      ).toBe(true);
      expect(writes).toEqual([]);
    });
test("one save retains changes across original tabs and serializes quality, language and format", async ({
  page,
}) => {
  const writes = await fixture(page, "dark");
  await page.getByLabel("Info Language").selectOption("fr");
  await page.getByLabel("Quality preset").selectOption("4");
  await page.getByRole("tab", { name: "Format", exact: true }).click();
  await page.getByLabel("Anime", { exact: true }).check();
  await expect(page.getByLabel("Display in show lists")).toHaveValues(["anime"]);
  await page.getByRole("tab", { name: "Advanced", exact: true }).click();
  await page.getByLabel("Required words", { exact: true }).fill("WEB, HEVC");
  await page.getByLabel("Airdate offset", { exact: true }).fill("-24");
  await page.getByRole("tab", { name: "Main", exact: true }).click();
  await expect(page.getByLabel("Info Language")).toHaveValue("fr");
  await page.getByRole("button", { name: "Save Changes", exact: true }).click();
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0]).toMatchObject({
    language: "fr",
    config: {
      anime: true,
      sports: false,
      airByDate: false,
      airdateOffset: -24,
      showLists: ["anime"],
      qualities: { allowed: [4], preferred: [] },
      release: { requiredWords: ["WEB", "HEVC"] },
    },
  });
});
