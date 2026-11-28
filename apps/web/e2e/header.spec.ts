import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const configuration = {
  main: {
    recentShows: [{ name: "Recently viewed show", showSlug: "tvdb42" }],
    logs: { numErrors: 2, numWarnings: 3, loggingLevels: { warning: 30 } },
    webInterface: { username: "menu-test" },
  },
  system: { news: { unread: 4 } },
  notifiers: {
    plex: { server: { enabled: true, host: ["plex.local"] } },
    kodi: { enabled: true, host: ["kodi.local"] },
    emby: { enabled: true, host: "emby.local" },
  },
  clients: { torrents: { enabled: true, method: "transmission" } },
  search: { general: { failedDownloads: { enabled: true } } },
  subtitles: { enabled: true },
};

test("header uses original natural PNG sizes, menu sprite offsets, labels and conditional links", async ({
  page,
}) => {
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() !== "GET") writes.push(request.url());
  });
  await page.route("**/api/v2/config", (route) => route.fulfill({ json: configuration }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/home/");
  const spriteResponse = await page.request.get("/images/menu/16x_sprite_colored_menu_icons.png");
  expect(spriteResponse.ok()).toBe(true);
  const spriteBytes = await spriteResponse.body();
  expect([spriteBytes.readUInt32BE(16), spriteBytes.readUInt32BE(20)]).toEqual([800, 16]);
  const icons = page.locator(".navbaricon");
  await expect(icons).toHaveCount(2);
  for (const icon of await icons.all()) {
    await expect(icon).toBeVisible();
    await expect
      .poll(() =>
        icon.evaluate((image: HTMLImageElement) => ({
          natural: [image.naturalWidth, image.naturalHeight],
          rendered: [image.width, image.height],
        })),
      )
      .toEqual({ natural: [23, 40], rendered: [23, 40] });
  }
  const menuItems: Record<string, string[]> = {
    Shows: [
      "Show List",
      "Add Shows",
      "Add Recommended Shows",
      "Manual Post-Processing",
      "Recently viewed show",
    ],
    Manage: [
      "Mass Update",
      "Change Indexer",
      "Backlog Overview",
      "Manage Searches",
      "Episode Status Management",
      "Update PLEX",
      "Update KODI",
      "Update Emby",
      "Manage Torrents",
      "Failed Downloads",
      "Missed Subtitle Management",
    ],
    Config: [
      "Help & Info",
      "General",
      "Backup & Restore",
      "Search Settings",
      "Search Providers",
      "Subtitles Settings",
      "Post-Processing",
      "Notifications",
      "Anime",
    ],
    Tools: [
      "News",
      "IRC",
      "Changelog",
      "View Errors",
      "View Warnings",
      "View Log",
      "Check For Updates",
      "Restart",
      "Shutdown",
      "Logout",
      "Server Status",
    ],
  };
  for (const [name, labels] of Object.entries(menuItems)) {
    const summary = page.locator(`summary[aria-label="${name}"]`);
    await summary.hover();
    const menu = summary.locator("..");
    await expect(menu.locator("li a")).toHaveCount(labels.length);
    for (const label of labels)
      await expect(
        menu.getByRole("link", {
          name: new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?:\\s*[0-9]+)?$`),
        }),
      ).toBeVisible();
    for (const sprite of await menu.locator("li a i").all()) {
      expect(
        await sprite.evaluate((element) => {
          const css = getComputedStyle(element);
          return { width: css.width, height: css.height, image: css.backgroundImage };
        }),
      ).toEqual({
        width: "16px",
        height: "16px",
        image: expect.stringContaining("/images/menu/16x_sprite_colored_menu_icons.png"),
      });
    }
  }
  await expect(page.locator(".menu-icon-viewlog-errors")).toHaveCSS(
    "background-position",
    "-336px 0px",
  );
  await expect(page.locator(".menu-icon-info")).toHaveCSS("background-position", "-418px 0px");
  await expect(page.getByRole("link", { name: "View Warnings", exact: false })).toHaveAttribute(
    "href",
    "/errorlogs/?level=30",
  );
  await expect(page.locator('summary[aria-label="Tools"] .menu-badge')).toHaveText("9");
  await expect(page.locator('summary[aria-label="Tools"] .menu-badge')).toHaveClass(/danger/);
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations).toEqual([]);
  expect(writes).toEqual([]);
});

test("mobile header uses Config and Tools text and hides unavailable menu actions", async ({
  page,
}) => {
  await page.route("**/api/v2/config", (route) =>
    route.fulfill({ json: { main: {}, notifiers: {}, clients: {}, search: {}, subtitles: {} } }),
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/home/");
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await expect(page.locator('summary[aria-label="Config"] .mobile-menu-label')).toBeVisible();
  await expect(page.locator('summary[aria-label="Tools"] .mobile-menu-label')).toBeVisible();
  for (const icon of await page.locator(".navbaricon").all()) await expect(icon).toBeHidden();
  await page.locator('summary[aria-label="Manage"]').click();
  await expect(page.getByRole("link", { name: "Mass Update" })).toBeVisible();
  for (const name of [
    "Update PLEX",
    "Update KODI",
    "Update Emby",
    "Manage Torrents",
    "Failed Downloads",
    "Missed Subtitle Management",
  ])
    await expect(page.getByRole("link", { name, exact: true })).toHaveCount(0);
  await page.locator('summary[aria-label="Tools"]').click();
  for (const name of ["View Errors", "View Warnings", "Logout"])
    await expect(page.getByRole("link", { name, exact: true })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
