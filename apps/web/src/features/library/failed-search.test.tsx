import { createElement, type AnchorHTMLAttributes } from "react";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { EpisodeSearchActions } from "./EpisodeSearchActions";
import { exampleEpisode, renderLibrary } from "./library-test-utils";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRoot: "" }));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
beforeEach(() => {
  vi.resetAllMocks();
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/search" ? { general: { failedDownloads: { enabled: true } } } : {},
  );
});
afterEach(cleanup);
it.each(["Downloaded", "Snatched", "Snatched (Proper)", "Snatched (Best)"])(
  "confirms failed-release retry for %s before queueing the exact episode",
  async (status) => {
    const user = userEvent.setup();
    renderLibrary(<EpisodeSearchActions slug="tvmaze83" episode={{ ...exampleEpisode, status }} />);
    await user.click(await screen.findByTitle("Retry Download"));
    expect(api).not.toHaveBeenCalledWith("search/failed", expect.anything());
    await user.click(screen.getByRole("button", { name: "Yes, mark failed and search" }));
    await screen.findByText("Search queued.");
    expect(api).toHaveBeenCalledWith("search/failed", {
      method: "PUT",
      body: JSON.stringify({ showSlug: "tvmaze83", episodes: ["s01e02"] }),
    });
  },
);
it("offers ordinary backlog retry and cancellation without marking the release failed", async () => {
  const user = userEvent.setup();
  renderLibrary(<EpisodeSearchActions slug="tvmaze83" episode={exampleEpisode} />);
  await user.click(await screen.findByTitle("Retry Download"));
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(api).toHaveBeenCalledTimes(1);
  await user.click(screen.getByTitle("Retry Download"));
  fireEvent(screen.getByRole("dialog"), new Event("cancel", { bubbles: true, cancelable: true }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await user.click(screen.getByTitle("Retry Download"));
  await user.click(screen.getByRole("button", { name: "No, search again" }));
  await screen.findByText("Search queued.");
  expect(api).toHaveBeenCalledWith("search/backlog", {
    method: "PUT",
    body: JSON.stringify({ showSlug: "tvmaze83", episodes: ["s01e02"] }),
  });
  expect(api).not.toHaveBeenCalledWith("search/failed", expect.anything());
});
it("uses ordinary search when failed-download handling is disabled", async () => {
  vi.mocked(api).mockResolvedValue({ general: { failedDownloads: { enabled: false } } });
  const user = userEvent.setup();
  renderLibrary(<EpisodeSearchActions slug="tvmaze83" episode={exampleEpisode} />);
  await user.click(screen.getByTitle("Forced Search"));
  await screen.findByText("Search queued.");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(api).toHaveBeenCalledWith("search/backlog", expect.anything());
});
