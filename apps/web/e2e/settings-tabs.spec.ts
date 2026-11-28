import { expect, test } from "@playwright/test";
const sections = {
  general: ["Misc", "Interface", "Advanced Settings"],
  anime: ["AnimeDB Settings", "Look & Feel"],
  search: ["Episode Search", "NZB Search", "Torrent Search"],
  providers: [
    "Provider Priorities",
    "Provider Options & Feel",
    "Configure Custom Newznab Providers",
    "Configure Custom Torrent Providers",
    "Configure Custom Torznab Providers",
    "Configure Custom Prowlarr Providers",
  ],
  postProcessing: ["Post-Processing", "Episode Naming", "Metadata", "Guessit"],
  subtitles: ["Subtitles Search", "Subtitles Plugin", "Plugin Settings"],
  notifications: ["Home Theater / NAS", "Devices", "Social"],
  backuprestore: ["Backup", "Restore"],
};

test.beforeEach(async ({ page }) => {
  await page.route("**/api/v2/config", (route) =>
    route.fulfill({
      json: {
        main: {
          launchBrowser: false,
          defaultPage: "home",
          webInterface: {},
          showDefaults: { quality: 3 },
        },
        layout: { themeName: "dark" },
        clients: { nzb: { enabled: true, method: "rss" } },
        postprocessing: { naming: { pattern: "%SN - S%0SE%0E - %EN" } },
        subtitles: { services: [{ name: "OpenSubtitles", enabled: true }] },
        metadata: { metadataProviders: { kodi: { name: "Kodi", id: "kodi", poster: false } } },
      },
    }),
  );
  await page.route("**/api/v2/providers", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v2/config/consts", (route) =>
    route.fulfill({ json: { qualities: { values: [], presets: [] } } }),
  );
  await page.route("**/home/loadShowNotifyLists", (route) => route.fulfill({ json: {} }));
});

for (const [section, titles] of Object.entries(sections))
  test(`${section} tabs select their own content without scrolling navigation away`, async ({
    page,
  }) => {
    await page.goto(`/config/${section}/`);
    const navigation = page.locator(".config-tabs");
    await expect(navigation).toBeVisible();
    for (const title of titles) {
      const link = navigation.getByRole("link", { name: title, exact: true });
      await link.click();
      await expect(link).toHaveAttribute("aria-current", "page");
      const panels = page.locator("#config-content > div:not([hidden])");
      await expect(panels).toHaveCount(1);
      await expect(panels.locator("input,select,textarea,button").first()).toBeVisible();
      const url = new URL(page.url());
      expect(url.pathname).toBe(`/config/${section}/`);
      expect(await panels.locator(":scope > section").getAttribute("id")).toBe(
        decodeURIComponent(url.hash.slice(1)),
      );
      const navBounds = await navigation.boundingBox();
      expect(navBounds!.y).toBeGreaterThanOrEqual(54);
    }
  });

test("deep links, history and section navigation keep active settings content synchronized", async ({
  page,
}) => {
  await page.goto("/config/general/#interface");
  await expect(page.getByLabel("Theme", { exact: true })).toBeVisible();
  expect((await page.locator(".config-tabs").boundingBox())!.y).toBeGreaterThanOrEqual(54);
  await page
    .locator(".config-tabs")
    .getByRole("link", { name: "Advanced Settings", exact: true })
    .click();
  await expect(page.getByLabel("GitHub personal access token", { exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByLabel("Theme", { exact: true })).toBeVisible();
  await page.goForward();
  await expect(page.getByLabel("GitHub personal access token", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("GitHub personal access token", { exact: true })).toBeVisible();
  await page.locator(".sub-menu").getByRole("link", { name: "Notifications", exact: true }).click();
  await expect(page.locator('.config-tabs a[aria-current="page"]')).toHaveText(
    "Home Theater / NAS",
  );
  await page.locator(".config-tabs").getByRole("link", { name: "Social", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Twitter", exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "KODI", exact: true })).toBeVisible();
});

test("settings controls stay in their original visible groups", async ({ page }) => {
  await page.goto("/config/general/");
  await expect(page.locator(".component-group-desc h3:visible")).toHaveText([
    "Misc",
    "Recommended shows",
    "Indexer",
    "Updates",
  ]);
  await page.locator(".config-tabs").getByRole("link", { name: "Interface", exact: true }).click();
  await expect(page.locator(".component-group-desc h3:visible")).toHaveText([
    "User Interface",
    "Web Interface",
  ]);
  await page.goto("/config/postProcessing/");
  await expect(page.locator(".component-group-desc h3:visible")).toHaveText([
    "Scheduled Post-Processing",
    "Automated Download Handling",
    "General Post-Processing",
  ]);
  await page.goto("/config/search/");
  await expect(page.locator(".component-group-desc h3:visible")).toHaveText([
    "General Search Settings",
    "Search Filters",
  ]);
  await page.locator(".config-tabs").getByRole("link", { name: "NZB Search", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "Location to store RSS xml", exact: true }),
  ).toBeVisible();
});
