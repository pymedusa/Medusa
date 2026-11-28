import { expect, test } from "@playwright/test";

for (const theme of ["dark", "light"]) {
  test(`episode rows retain original status colors and compact spacing in ${theme}`, async ({
    page,
  }) => {
    await page.route("**/api/v2/series/tvdb9999?*", (route) =>
      route.fulfill({
        json: {
          id: { slug: "tvdb9999" },
          title: "Style fixture",
          indexer: "tvdb",
          config: { paused: true, qualities: { allowed: [1], preferred: [4] } },
        },
      }),
    );
    await page.route("**/api/v2/series/tvdb9999/episodes?*", (route) =>
      route.fulfill({
        json: ["Skipped", "Skipped", "Unaired", "Wanted", "Snatched", "Downloaded", "Archived"].map(
          (status, index) => ({
            slug: `s01e0${index + 1}`,
            season: 1,
            episode: index + 1,
            title: `Episode ${index + 1}`,
            description: "Fixture episode plot",
            airDate: "2026-11-20T05:00:00+00:00",
            status,
            quality: status === "Downloaded" ? 1 : 0,
          }),
        ),
      }),
    );
    await page.goto("/home/displayShow?showslug=tvdb9999");
    const skipped = page.locator(".episode-table tr.episode-state-skipped");
    await expect(skipped).toHaveCount(2);
    await page.evaluate((value) => {
      document.documentElement.dataset.theme = value;
    }, theme);
    const actions = page.getByRole("navigation", { name: "Show actions" });
    await expect(actions).toBeVisible();
    await expect(
      page.locator("#page-submenu").getByRole("link", { name: "Edit", exact: true }),
    ).toHaveAttribute("href", "/home/editShow?showslug=tvdb9999");
    const edit = actions.getByRole("link", { name: "Edit", exact: true });
    await expect(edit).toHaveCSS("font-size", "12px");
    await expect(edit).toHaveCSS("height", "26px");
    for (const action of await actions.locator(".show-action-button").all()) {
      await expect(action).toHaveCSS("height", "26px");
      await expect(action).toHaveCSS("padding", "4px 10px");
      await expect(action).toHaveCSS("border-radius", "1px");
      await expect(action).toHaveCSS("background-image", /linear-gradient/);
    }
    await expect(edit.locator(".show-action-icon")).toHaveCSS("width", "16px");
    await expect(edit.locator(".show-action-icon")).toHaveCSS(
      "background-position",
      "-64px -112px",
    );
    expect((await edit.boundingBox())!.y).toBeGreaterThanOrEqual(54);
    await expect(edit).toHaveCSS(
      "color",
      theme === "dark" ? "rgb(255, 255, 255)" : "rgb(51, 51, 51)",
    );
    await expect(page.locator(".show-selector .select-show")).toHaveCSS("height", "25px");
    await page.setViewportSize({ width: 390, height: 844 });
    for (const action of await actions.locator(".show-action-button").all()) {
      await expect(action).toHaveCSS("height", "26px");
    }
    const selectorBounds = await page.locator(".show-selector .select-show").boundingBox();
    expect(selectorBounds!.x).toBeGreaterThanOrEqual(0);
    expect(selectorBounds!.x + selectorBounds!.width).toBeLessThanOrEqual(390);
    await page.setViewportSize({ width: 1280, height: 720 });
    for (const row of await skipped.all()) {
      await expect(row).toHaveCSS("background-color", "rgb(190, 222, 237)");
      await expect(row).toHaveCSS("color", "rgb(0, 0, 0)");
      await expect(row.locator("td").first()).toHaveCSS("padding", "4px");
      await expect(row.locator("td").first()).toHaveCSS("border-left-width", "0px");
      await expect(row.locator("td").nth(1)).toHaveCSS("border-top-color", "rgb(34, 34, 34)");
      expect((await row.boundingBox())!.height).toBeLessThan(42);
    }
    for (const [status, color] of Object.entries({
      unaired: "rgb(245, 241, 228)",
      wanted: "rgb(255, 176, 176)",
      snatched: "rgb(235, 193, 234)",
      allowed: "rgb(255, 218, 138)",
      preferred: "rgb(195, 227, 200)",
    }))
      await expect(page.locator(`.episode-table tr.episode-state-${status}`).first()).toHaveCSS(
        "background-color",
        color,
      );
    await skipped.first().hover();
    await expect(skipped.first()).toHaveCSS("opacity", "0.8");
    await expect(skipped.first().locator(".episode-plot")).toHaveCSS("padding", "0px");
  });
}

for (const pagination of [true, false]) {
  test(`season jumps clear the fixed header with pagination ${pagination ? "enabled" : "disabled"}`, async ({
    page,
  }) => {
    await page.route("**/api/v2/series/tvdb9999?*", (route) =>
      route.fulfill({
        json: {
          id: { slug: "tvdb9999" },
          title: "Season jump fixture",
          indexer: "tvdb",
          config: { paused: true, qualities: { allowed: [], preferred: [] } },
        },
      }),
    );
    await page.route("**/api/v2/config/layout", (route) =>
      route.fulfill({
        json: {
          show: { specials: false, pagination: { enable: pagination } },
        },
      }),
    );
    await page.route("**/api/v2/series/tvdb9999/episodes?*", (route) =>
      route.fulfill({
        json: Array.from({ length: 114 }, (_, index) => ({
          slug: `s${Math.floor(index / 3) + 1}e${(index % 3) + 1}`,
          season: Math.floor(index / 3) + 1,
          episode: (index % 3) + 1,
          title: `Episode ${index + 1}`,
          status: "Skipped",
          quality: 0,
        })),
      }),
    );
    await page.goto("/home/displayShow?showslug=tvdb9999");
    await page.getByLabel("Jump to Season", { exact: true }).selectOption("1");
    await expect(page.locator("#season-1")).toBeVisible();
    await expect
      .poll(async () => {
        const box = await page.locator("#season-1").boundingBox();
        return !!box && box.y >= 54 && box.y + box.height <= page.viewportSize()!.height;
      })
      .toBe(true);
    await expect(page).toHaveURL(/#season-1$/);
    await expect(page.locator(".episode-pagination")).toHaveCount(pagination ? 1 : 0);
  });
}
