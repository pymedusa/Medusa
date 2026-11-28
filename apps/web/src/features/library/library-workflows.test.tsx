import { LibraryTable } from "./LibraryTable";
import { SeasonNavigation } from "./SeasonNavigation";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createElement, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, webRequest } from "../../lib/api";
import { EpisodeSubtitles } from "./EpisodeSubtitles";
import { SceneNumberingForm } from "./SceneNumberingForm";
import { AddShowForm } from "./AddShowForm";
import { EpisodesPanel } from "./EpisodesPanel";
import { RenamePage } from "./RenamePage";
import { SearchResultsTable } from "./SearchResultsTable";
import { ShowSearchForm } from "./ShowSearchForm";
import type { IndexerResult } from "./library-data";

vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn(), webRoot: "" }));
vi.mock("../../components/AppLink", () => ({
  AppLink: ({ children, ...props }: { children: ReactNode; href: string }) =>
    createElement("a", props, children),
}));
const apiMock = vi.mocked(api);
const webMock = vi.mocked(webRequest);
const show: IndexerResult = {
  indexer: "tvdb",
  indexerId: 1,
  id: 123,
  title: "Example Show",
  date: "2024",
  network: "Network",
  added: false,
};
function renderFeature(component: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={queryClient}>{component}</QueryClientProvider>);
}
function payload(call: unknown): unknown {
  return JSON.parse(String((call as RequestInit).body));
}
beforeEach(() => {
  vi.resetAllMocks();
});
afterEach(cleanup);

describe("library workflow contracts", () => {
  it("adds a selected show with numeric status and selected qualities", async () => {
    apiMock.mockImplementation(async (path) => {
      if (path === "config/main") return { rootDirs: [0, "/tv"] };
      if (path === "config/consts") return { qualities: { values: [{ value: 4, name: "HDTV" }] } };
      if (path === "series") return { name: "queued" };
      throw new Error(`Unexpected endpoint ${path}`);
    });
    const user = userEvent.setup();
    const added = vi.fn();
    renderFeature(<AddShowForm show={show} onAdded={added} />);
    await waitFor(() => expect(screen.getByLabelText("Library root folder")).toHaveValue("/tv"));
    await user.click((await screen.findAllByLabelText("HDTV"))[0]!);
    await user.click(screen.getByRole("button", { name: "Add to library" }));
    await waitFor(() => expect(added).toHaveBeenCalledOnce());
    const request = apiMock.mock.calls.find(([path]) => path === "series");
    expect(payload(request?.[1])).toEqual({
      id: { tvdb: 123 },
      options: {
        rootDir: "/tv",
        language: "en",
        status: 5,
        statusAfter: 5,
        showLists: [],
        anime: false,
        scene: false,
        seasonFolders: true,
        subtitles: false,
        quality: { allowed: [4], preferred: [] },
      },
    });
  });

  it("applies a numeric wanted status only to selected episodes", async () => {
    apiMock.mockImplementation(async (path, options) => {
      if (options?.method === "PATCH") return { s01e01: { status: 200 } };
      if (path.startsWith("series/tvdb123/episodes"))
        return [{ slug: "s01e01", season: 1, episode: 1, title: "Pilot", status: "Skipped" }];
      throw new Error(`Unexpected endpoint ${path}`);
    });
    const user = userEvent.setup();
    renderFeature(<EpisodesPanel slug="tvdb123" />);
    await user.click(await screen.findByLabelText("Select s01e01 Pilot"));
    await user.selectOptions(screen.getByLabelText("Change status to:"), "3");
    await user.click(screen.getByRole("button", { name: "Apply status" }));
    await screen.findByText("Episode operation completed.");
    const request = apiMock.mock.calls.find(([, options]) => options?.method === "PATCH");
    expect(request?.[0]).toBe("series/tvdb123/episodes");
    expect(payload(request?.[1])).toEqual({ s01e01: { status: 3 } });
  });

  it("requires selection before applying an episode rename", async () => {
    apiMock.mockImplementation(async (_path, options) =>
      payload(options) && (payload(options) as { type: string }).type === "TEST_RENAME"
        ? [
            {
              slug: "s01e01",
              season: 1,
              episode: 1,
              title: "Pilot",
              file: { location: "/tv/old.mkv", properPath: "Season 01/new" },
            },
          ]
        : undefined,
    );
    const user = userEvent.setup();
    renderFeature(<RenamePage slug="tvdb123" />);
    expect(screen.getByRole("button", { name: "Rename 0 selected episodes" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Generate preview" }));
    await user.click(await screen.findByLabelText("Rename s01e01"));
    await user.click(screen.getByRole("button", { name: "Rename 1 selected episodes" }));
    await waitFor(() =>
      expect(
        apiMock.mock.calls.some(
          ([, options]) =>
            JSON.stringify(payload(options)) ===
            JSON.stringify({ type: "RENAME_EPISODES", episodes: ["s01e01"] }),
        ),
      ).toBe(true),
    );
  });

  it("reports a rejected download instead of showing a success state", async () => {
    webMock.mockResolvedValue({ result: "failure", message: "Download client offline" });
    const user = userEvent.setup();
    renderFeature(
      <SearchResultsTable
        results={[
          {
            identifier: "release-1",
            release: "Example.S01E01.HDTV",
            provider: { id: "test", name: "Test Provider" },
            quality: 4,
            size: 1024,
            seeders: 10,
          },
        ]}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Download" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Download client offline");
    expect(webMock).toHaveBeenCalledWith(
      "home/pickManualSearch?provider=test&identifier=release-1",
    );
    expect(screen.queryByText("Release sent to the download client.")).not.toBeInTheDocument();
  });

  it("maps indexer tuple results without allowing already-added shows", async () => {
    apiMock.mockResolvedValue({
      results: [
        ["TVDB", 1, "", 123, "Example Show", "2024", "Network", "", false],
        ["TVDB", 1, "", 456, "Already Added", "", "", "", true],
      ],
    });
    const user = userEvent.setup();
    const selected = vi.fn();
    renderFeature(<ShowSearchForm onSelect={selected} />);
    await user.type(screen.getByLabelText("Show name or indexer ID"), "Example");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByRole("button", { name: "Already in library" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Select show" }));
    expect(selected).toHaveBeenCalledWith({ ...show, language: "en" });
  });
});

it("preserves legacy scene-numbering parameter names", async () => {
  webMock.mockResolvedValue({ success: true });
  const user = userEvent.setup();
  renderFeature(
    <SceneNumberingForm
      slug="tvdb123"
      episode={{ slug: "s01e02", season: 1, episode: 2, title: "Episode", status: "Downloaded" }}
    />,
  );
  await user.clear(screen.getByLabelText(/Scene season/));
  await user.type(screen.getByLabelText(/Scene season/), "3x4");
  await user.click(screen.getByRole("button", { name: "Save numbering" }));
  await screen.findByText("Scene numbering updated.");
  expect(webMock).toHaveBeenCalledWith(
    "home/setSceneNumbering?showslug=tvdb123&for_season=1&for_episode=2&scene_season=3&scene_episode=4",
  );
});
it("selects manual subtitles using the legacy picked_id parameter", async () => {
  webMock
    .mockResolvedValueOnce({
      result: "success",
      subtitles: [
        { id: "sub-7", filename: "Episode.en.srt", lang: "en", provider: "Provider", score: 100 },
      ],
    })
    .mockResolvedValueOnce({ result: "success" });
  const user = userEvent.setup();
  renderFeature(
    <EpisodeSubtitles
      slug="tvdb123"
      episode={{ slug: "s01e02", season: 1, episode: 2, title: "Episode", status: "Downloaded" }}
    />,
  );
  await user.click(screen.getByRole("button", { name: "Manual subtitle search" }));
  await user.click(await screen.findByRole("button", { name: "Download subtitle" }));
  await screen.findByText("Subtitle download completed.");
  expect(webMock).toHaveBeenNthCalledWith(
    1,
    "home/manualSearchSubtitles?showslug=tvdb123&season=1&episode=2",
  );
  expect(webMock).toHaveBeenNthCalledWith(
    2,
    "home/manualSearchSubtitles?showslug=tvdb123&season=1&episode=2&picked_id=sub-7",
  );
});

it("filters library columns and retains original column preference cookies", async () => {
  apiMock.mockResolvedValue({ qualities: { values: [] } });
  const user = userEvent.setup();
  renderFeature(
    <LibraryTable
      layout="simple"
      stats={{}}
      shows={[
        { id: { slug: "tvdb123" }, title: "First Show", network: "BBC One" },
        { id: { slug: "tvdb456" }, title: "Second Show", network: "HBO" },
      ]}
    />,
  );
  await user.type(screen.getByLabelText("Filter Network"), "BBC");
  expect(screen.getByRole("link", { name: "First Show" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Second Show" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "tvdb" })).toHaveAttribute(
    "href",
    "https://www.thetvdb.com/dereferrer/series/123",
  );
  expect(screen.getByRole("img", { name: "BBC One" })).toHaveAttribute(
    "src",
    "/images/network/bbc-one.png",
  );
  await user.click(screen.getByText("Columns", { selector: "summary" }));
  await user.click(screen.getByRole("checkbox", { name: "Network" }));
  expect(screen.queryByLabelText("Filter Network")).not.toBeInTheDocument();
  expect(document.cookie).toContain("home-simple-Network=true");
  document.cookie = "home-simple-Network=; path=/; max-age=0";
});
it("persists the original specials preference and exposes season anchors", async () => {
  let specials = false;
  apiMock.mockImplementation(async (path, options) => {
    if (path === "config/layout") return { show: { specials, showListOrder: ["Series"] } };
    if (path === "config/main" && options?.method === "PATCH") {
      specials = JSON.parse(String(options.body)).layout.show.specials;
      return {};
    }
    if (path.startsWith("series/tvdb123/episodes"))
      return [
        { slug: "s00e01", season: 0, episode: 1, title: "Special", status: "Skipped" },
        { slug: "s01e01", season: 1, episode: 1, title: "Pilot", status: "Skipped" },
      ];
    throw new Error(`Unexpected endpoint ${path}`);
  });
  const user = userEvent.setup();
  renderFeature(
    <>
      <SeasonNavigation slug="tvdb123" />
      <EpisodesPanel slug="tvdb123" />
    </>,
  );
  await screen.findByRole("button", { name: "Show" });
  expect(screen.queryByLabelText("Select s00e01 Special")).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Show" }));
  expect(await screen.findByLabelText("Select s00e01 Special")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Specials" })).toHaveAttribute("href", "#season-0");
  expect(apiMock).toHaveBeenCalledWith("config/main", {
    method: "PATCH",
    body: JSON.stringify({ layout: { show: { specials: true, showListOrder: ["Series"] } } }),
  });
});
