import { useState } from "react";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { ShowQualityChooser } from "./ShowQualityChooser";
import { renderLibrary } from "./library-test-utils";
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api).mockResolvedValue({
    qualities: {
      values: [
        { value: 1, name: "SD TV" },
        { value: 2, name: "SD DVD" },
        { value: 4, name: "HD TV" },
      ],
      presets: [
        { value: 3, name: "SD" },
        { value: 4, name: "HD" },
      ],
    },
  });
});
afterEach(cleanup);
function QualityFixture() {
  const [value, setValue] = useState({ allowed: [1, 2], preferred: [] as number[] });
  return <ShowQualityChooser value={value} onChange={setValue} />;
}
it("shows the matching original preset and switches to explicit allowed/preferred multi-selects", async () => {
  const user = userEvent.setup();
  renderLibrary(<QualityFixture />);
  await screen.findByRole("option", { name: "SD" });
  expect(screen.getByLabelText("Quality preset")).toHaveValue("3");
  expect(screen.queryByLabelText("Allowed qualities")).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Quality preset"), "4");
  expect(screen.getByText("HD TV", { selector: "strong" })).toBeVisible();
  await user.selectOptions(screen.getByLabelText("Quality preset"), "custom");
  expect(screen.getByLabelText("Allowed qualities")).toHaveValue(["4"]);
  await user.selectOptions(screen.getByLabelText("Preferred qualities"), "2");
  expect(screen.getByText(/But it will stop searching/)).toHaveTextContent("SD DVD");
  expect(vi.mocked(api).mock.calls.every(([, options]) => !options?.method)).toBe(true);
});
