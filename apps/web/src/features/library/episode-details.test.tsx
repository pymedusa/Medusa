import { createElement, type AnchorHTMLAttributes } from "react";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, webRequest } from "../../lib/api";
import { EpisodeSceneCell } from "./EpisodeSceneCell";
import { EpisodeSubtitlesCell } from "./EpisodeSubtitlesCell";
import { EpisodeTitleCell } from "./EpisodeTitleCell";
import { EpisodeSearchActions } from "./EpisodeSearchActions";
import { EpisodeStatusCell } from "./EpisodeStatusCell";
import { exampleEpisode, renderLibrary } from "./library-test-utils";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn(), webRoot: "" }));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
afterEach(cleanup);
beforeEach(() => vi.resetAllMocks());
it("opens absolute scene numbering only on demand and saves the anime mapping", async () => {
  vi.mocked(webRequest).mockResolvedValue({ success: true });
  const user = userEvent.setup();
  renderLibrary(
    <EpisodeSceneCell
      slug="tvmaze83"
      episode={{ ...exampleEpisode, absoluteNumber: 12, scene: { absoluteNumber: 14 } }}
      absolute
    />,
  );
  expect(screen.queryByLabelText(/Scene absolute number/)).not.toBeInTheDocument();
  await user.click(screen.getByLabelText("Edit scene numbering for s01e02 absolute"));
  const input = await screen.findByLabelText(/Scene absolute number/);
  expect(input).toHaveValue("14");
  await user.clear(input);
  await user.type(input, "15");
  await user.click(screen.getByRole("button", { name: "Save numbering" }));
  await screen.findByText("Scene numbering updated.");
  expect(webRequest).toHaveBeenCalledWith(
    "home/setSceneNumbering?showslug=tvmaze83&for_absolute=12&scene_absolute=15",
  );
});
it("shows subtitle languages, defers searches until requested, and displays provider failures", async () => {
  vi.mocked(webRequest).mockResolvedValue({
    result: "failure",
    description: "Provider unavailable",
  });
  const user = userEvent.setup();
  renderLibrary(
    <EpisodeSubtitlesCell
      slug="tvmaze83"
      episode={{ ...exampleEpisode, subtitles: ["en", "fr"] }}
    />,
  );
  expect(screen.getByRole("img", { name: "fr" })).toHaveAttribute(
    "src",
    "/images/subtitles/flags/fr.png",
  );
  expect(webRequest).not.toHaveBeenCalled();
  await user.click(screen.getByLabelText("Subtitles for s01e02"));
  await user.click(await screen.findByRole("button", { name: "Manual subtitle search" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Provider unavailable");
  expect(webRequest).toHaveBeenCalledWith(
    "home/manualSearchSubtitles?showslug=tvmaze83&season=1&episode=2",
  );
});
it("shows the subtitle-search icon when no languages are available", () => {
  renderLibrary(<EpisodeSubtitlesCell slug="tvmaze83" episode={exampleEpisode} />);
  expect(screen.getByRole("img", { name: "Search subtitles" })).toHaveAttribute(
    "src",
    "/images/closed_captioning.png",
  );
});
it("exposes episode plots and keeps a useful title for unnamed episodes", async () => {
  const user = userEvent.setup();
  const view = renderLibrary(
    <EpisodeTitleCell episode={{ ...exampleEpisode, description: "The plot." }} />,
  );
  await user.click(screen.getByLabelText("Plot for The episode"));
  expect(screen.getByText("The plot.")).toBeVisible();
  view.rerender(<EpisodeTitleCell episode={{ ...exampleEpisode, title: "" }} />);
  expect(screen.getByText("Untitled episode")).toBeInTheDocument();
  expect(screen.queryByRole("img")).not.toBeInTheDocument();
});
it("queues a search for the exact episode and preserves the manual-search URL", async () => {
  vi.mocked(api).mockResolvedValue({});
  const user = userEvent.setup();
  renderLibrary(<EpisodeSearchActions slug="tvmaze83" episode={exampleEpisode} />);
  expect(screen.getByRole("link", { name: "Manual search s01e02" })).toHaveAttribute(
    "href",
    "/home/snatchSelection?showslug=tvmaze83&season=1&episode=2&manual_search_type=episode",
  );
  await user.click(screen.getByRole("button", { name: "Search s01e02" }));
  await screen.findByText("Search queued.");
  expect(api).toHaveBeenCalledWith("search/backlog", {
    method: "PUT",
    body: JSON.stringify({ showSlug: "tvmaze83", episodes: ["s01e02"] }),
  });
});
it("blocks automatic search and watched mutations for unaired episodes", () => {
  renderLibrary(
    <>
      <EpisodeSearchActions slug="tvmaze83" episode={{ ...exampleEpisode, status: "Unaired" }} />
      <EpisodeStatusCell
        slug="tvmaze83"
        episode={{ ...exampleEpisode, status: "Unaired" }}
        quality="HDTV"
        qualityKey="hdtv"
      />
    </>,
  );
  expect(screen.getByRole("button", { name: "Search s01e02" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: /Mark watched/ })).not.toBeInTheDocument();
  expect(api).not.toHaveBeenCalled();
});
it("reports per-episode watched update failures without changing the displayed state", async () => {
  vi.mocked(api).mockResolvedValue({ s01e02: { status: 500 } });
  const user = userEvent.setup();
  renderLibrary(
    <EpisodeStatusCell
      slug="tvmaze83"
      episode={{ ...exampleEpisode, watched: true }}
      quality="HDTV"
      qualityKey="hdtv"
    />,
  );
  expect(screen.getByText("HDTV")).toHaveClass("hdtv");
  await user.click(screen.getByRole("button", { name: "Mark unwatched s01e02" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not update: s01e02");
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Mark unwatched s01e02" })).toBeEnabled(),
  );
});
