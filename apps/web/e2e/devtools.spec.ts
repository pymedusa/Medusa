import { expect, test } from "@playwright/test";
test.skip(!process.env.MEDUSA_DEV_TEST_URL, "Set MEDUSA_DEV_TEST_URL to the Vite dev server");
test("development tools inspect the running Query and Router instances", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${process.env.MEDUSA_DEV_TEST_URL}/home/`);
  await expect(page.getByRole("heading", { name: "Show List", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open TanStack Devtools", exact: true }).click();
  await page.getByRole("button", { name: "TanStack Query", exact: true }).click();
  await expect(page.getByText('["shows"]', { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "TanStack Router", exact: true }).click();
  await expect(page.getByText("/home/", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "TanStack Form", exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

for (const width of [390, 1440]) {
  test(`Medusa button styles do not leak into devtools at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(`${process.env.MEDUSA_DEV_TEST_URL}/home/`);
    const trigger = page.getByRole("button", { name: "Open TanStack Devtools", exact: true });
    await expect(trigger).toBeVisible();
    await expect(trigger).toHaveCSS("min-height", "0px");
    await expect(trigger).toHaveCSS("padding", "0px");
    await expect(trigger).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
    await trigger.click();
    const close = page.getByRole("button", { name: "Close TanStack Devtools", exact: true });
    await expect(close).toHaveCSS("padding", "0px");
    await expect(close).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
    await expect(page.getByLabel("Layout", { exact: true })).toHaveCSS(
      "background-color",
      "rgb(255, 255, 255)",
    );
  });
}
