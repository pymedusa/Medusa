import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createElement, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, webRequest } from "../../lib/api";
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
    await user.type(screen.getByLabelText("Library root folder"), "/tv");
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
    expect(selected).toHaveBeenCalledWith(show);
  });
});
