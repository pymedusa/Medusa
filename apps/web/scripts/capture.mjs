import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
const output = process.env.MEDUSA_EVIDENCE_DIR ?? "/tmp/medusa-react-evidence";
await mkdir(output, { recursive: true });
const browser = await chromium.launch();
const captures = [
  ["desktop", 1440, 900],
  ["tablet", 820, 1180],
  ["phone", 390, 844],
].flatMap(([name, width, height]) =>
  ["dark", "light"].map((theme) => ({ name, width, height, theme })),
);
await Promise.all(
  captures.map(async ({ name, width, height, theme }) => {
    const page = await browser.newPage({ viewport: { width, height }, colorScheme: theme });
    const base =
      theme === "light"
        ? `${process.env.MEDUSA_PREFIX_TEST_URL ?? "http://127.0.0.1:8082"}/medusa`
        : (process.env.MEDUSA_TEST_URL ?? "http://127.0.0.1:8081");
    await page.goto(`${base}/home/`);
    await page.getByRole("heading", { name: "Show List", exact: true }).waitFor();
    await page.screenshot({ path: `${output}/after-${theme}-${name}.png`, fullPage: true });
    await page.close();
  }),
);
await browser.close();
