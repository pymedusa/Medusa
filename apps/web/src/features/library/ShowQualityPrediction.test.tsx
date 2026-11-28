import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { ShowQualityPrediction } from "./ShowQualityPrediction";
import { renderLibrary } from "./library-test-utils";
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
it("previews the draft quality backlog and only archives after an explicit action", async () => {
  let archived = false;
  vi.mocked(api).mockImplementation(async (_path, options) => {
    if (options?.method === "POST") {
      archived = true;
      return {};
    }
    return { existing: 4, new: archived ? 4 : 9 };
  });
  const user = userEvent.setup();
  renderLibrary(
    <ShowQualityPrediction slug="tvmaze83" value={{ allowed: [1, 2], preferred: [4] }} />,
  );
  expect(await screen.findByText(/Backlog will increase/)).toHaveTextContent("5 episodes");
  expect(api).toHaveBeenCalledWith("series/tvmaze83/legacy/backlogged?allowed=1%2C2&preferred=4");
  expect(vi.mocked(api).mock.calls.every(([, options]) => !options?.method)).toBe(true);
  await user.click(screen.getByRole("button", { name: "Archive episodes" }));
  await screen.findByText("Successfully archived episodes.");
  expect(api).toHaveBeenCalledWith("series/tvmaze83/operation", {
    method: "POST",
    body: JSON.stringify({ type: "ARCHIVE_EPISODES" }),
  });
  await screen.findByText("This change won't affect your backlogged episodes");
});
