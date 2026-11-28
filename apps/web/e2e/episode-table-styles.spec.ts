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
