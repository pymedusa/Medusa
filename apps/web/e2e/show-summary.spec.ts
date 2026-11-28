import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";

const banner = fileURLToPath(
  new URL("../../../themes/dark/assets/img/banner.png", import.meta.url),
);
for (const theme of ["dark", "light"]) {
  for (const hasBanner of [true, false]) {
    test(`show summary preserves spacing in ${theme} with banner ${hasBanner ? "available" : "missing"}`, async ({
      page,
    }) => {
      await page.route("**/api/v2/series/tvdb9999?*", (route) =>
        route.fulfill({
          json: {
            id: { slug: "tvdb9999" },
            title: "Summary fixture",
            indexer: "tvdb",
            plot: "A short plot with the original gap below it.",
            network: "Cartoon Network",
            status: "Ended",
            genres: ["Comedy"],
            config: {
              paused: true,
              defaultEpisodeStatus: "Skipped",
              qualities: { allowed: [1], preferred: [] },
              location: `/tv/${"a-long-show-directory-".repeat(10)}`,
            },
          },
        }),
      );
      await page.route("**/api/v2/series/tvdb9999/episodes?*", (route) =>
        route.fulfill({ json: [] }),
      );
      await page.route("**/cache/images/tvdb/9999.banner.jpg", (route) =>
        hasBanner
          ? route.fulfill({ path: banner, contentType: "image/png" })
          : route.fulfill({ status: 404 }),
      );
      await page.goto(
        `${process.env.MEDUSA_DEV_TEST_URL ?? ""}/home/displayShow?showslug=tvdb9999`,
      );
      await expect(page.locator(".summaryTable")).toBeVisible();
      await expect(page.locator(".legacy-show-page h1")).toHaveCSS("font-size", "36px");
      await expect(page.getByRole("button", { name: "Search selected", exact: true })).toHaveCount(
        0,
      );
      await expect(
        page.getByRole("button", { name: "Remove episode records", exact: true }),
      ).toHaveCount(0);
      await expect(page.locator(".episode-column-filters")).toHaveCount(0);
      await page.evaluate((value) => {
        document.documentElement.dataset.theme = value;
      }, theme);
      await expect(page.locator("#summaryBackground")).toHaveCSS("padding", "10px");
      await expect(page.locator("#summaryBackground")).toHaveCSS(
        "background-color",
        theme === "dark" ? "rgba(61, 61, 61, 0.8)" : "rgba(240, 240, 240, 0.8)",
      );
      await expect(page.locator(".summaryTable .show-plot")).toHaveCSS("padding", "0px 0px 15px");
      await expect(page.locator(".summaryTable th").first()).toHaveCSS(
        "padding",
        "0px 6px 1px 0px",
      );
      for (const node of await page
        .locator(
          ".summaryTable, .summaryTable tr, .summaryTable th, .show-flags-table, .show-flags-table tr, .show-flags-table th",
        )
        .all())
        await expect(node).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
      const image = page.locator(".show-summary-banner img");
      if (hasBanner) {
        await expect(image).toBeVisible();
        await expect
          .poll(() => image.evaluate((node) => (node as HTMLImageElement).naturalWidth))
          .toBeGreaterThan(0);
        const box = (await image.boundingBox())!;
        expect(box.height).toBe(50);
        expect(box.width / box.height).toBeCloseTo(5.4, 1);
      } else {
        await expect(page.locator(".show-summary-banner")).toBeHidden();
        await expect(page.locator(".show-summary-banner .poster-placeholder")).toHaveCount(0);
      }
      await page.setViewportSize({ width: 390, height: 844 });
      await expect(page.locator(".show-summary-banner")).toBeHidden();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
    });
  }
}
