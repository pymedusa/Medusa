import { expect, test } from "@playwright/test";

for (const theme of ["dark", "light"])
  for (const width of [1280, 390])
    test(`original settings panel and control dimensions in ${theme} at ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 844 });
      await page.route("**/api/v2/config", (route) =>
        route.fulfill({
          json: {
            main: { launchBrowser: false, defaultPage: "home", logs: { nr: 5, size: 10 } },
            layout: { themeName: theme },
          },
        }),
      );
      await page.goto("/config/general/");
      await expect(page.getByRole("heading", { name: "General Configuration" })).toBeVisible();
      await page.evaluate((value) => {
        document.documentElement.dataset.theme = value;
      }, theme);
      const panel = page.locator("#config-content > div:not([hidden])");
      await expect(panel).toHaveCSS(
        "background-color",
        theme === "dark" ? "rgb(61, 61, 61)" : "rgb(247, 247, 247)",
      );
      await expect(page.getByRole("heading", { name: "General Configuration" })).toHaveCSS(
        "font-size",
        "36px",
      );
      await expect(panel.getByRole("heading", { name: "Misc", exact: true })).toHaveCSS(
        "font-size",
        "24px",
      );
      const number = page.getByRole("spinbutton", { name: "Number of Log files saved" });
      await expect(number).toHaveCSS("width", "75px");
      await expect(number).toHaveCSS("height", "30px");
      await expect(panel.locator(".control-label").first()).toHaveCSS("font-weight", "700");
      await expect(panel.getByRole("button", { name: "Save Changes" }).first()).toHaveCSS(
        "min-height",
        "26px",
      );
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
    });
