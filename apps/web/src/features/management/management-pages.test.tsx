import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import type { ReactElement } from "react";
import { api, fetchAll } from "../../lib/api";
import { EpisodeManagementPage } from "./EpisodeManagementPage";
import { FailedDownloadsPage } from "./FailedDownloadsPage";
import { ManagementPage } from "./ManagementPage";
import { SearchesPage } from "./SearchesPage";
import { MassEditPage } from "./MassEditPage";
import { MassUpdatePage } from "./MassUpdatePage";

vi.mock("../../lib/api", () => ({ api: vi.fn(), fetchAll: vi.fn(), webRoot: "" }));
const shows = [
  {
    id: { slug: "tvdb1" },
    title: "First Show",
    config: { rootDir: "/tv", location: "/tv/First Show", paused: false },
  },
  {
    id: { slug: "tvmaze2" },
    title: "Second Show",
    config: { rootDir: "/anime", location: "/anime/Second Show", paused: false },
  },
];
const grouped = {
  tvdb1: { name: "First Show", episodes: [{ slug: "s01e01", name: "Episode A", subtitles: [] }] },
  tvmaze2: {
    name: "Second Show",
    episodes: [{ slug: "s01e01", name: "Episode B", subtitles: ["nl"] }],
  },
};
const schedulers = [
  "backlog",
  "dailySearch",
  "properFinder",
  "subtitlesFinder",
  "downloadHandler",
].map((key) => ({ key, isEnabled: true, isActive: false, nextRun: 120000 }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  window.history.replaceState({}, "", "/");
  sessionStorage.clear();
  vi.mocked(fetchAll).mockResolvedValue(shows);
  vi.mocked(api).mockImplementation(async (path, options) => {
    if (options?.method) return { count: 2, errors: 0 };
    if (path === "config/layout") return { backlogOverview: { period: "all", status: "all" } };
    if (path === "config/consts")
      return {
        qualities: {
          values: [
            { value: 1, name: "SD" },
            { value: 4, name: "HD" },
          ],
        },
      };
    if (path === "config/subtitles")
      return {
        wantedLanguages: [
          { id: "eng", name: "English" },
          { id: "nld", name: "Dutch" },
        ],
      };
    if (path === "config/system") return { schedulers };
    if (path.startsWith("internal/getEpisodeStatus")) return { episodeStatus: grouped };
    if (path.startsWith("internal/getSubtitleMissed")) return grouped;
    if (path.startsWith("internal/getFailed"))
      return [
        { id: 7, release: "Release A", size: 123, provider: { name: "Provider A" } },
        { id: 9, release: "Release B", size: 456, provider: { name: "Provider B" } },
      ];
    if (path.startsWith("internal/getEpisodeBacklog"))
      return [{ slug: "tvdb1", name: "First Show", episodes: grouped.tvdb1.episodes }];
    throw new Error(`Unexpected fixture endpoint ${path}`);
  });
});
function mount(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const router = createRouter({
    routeTree: createRootRoute({ component: () => element }),
    history: createMemoryHistory({ initialEntries: ["/"] }),
  });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return client;
}
function requestBody(path: string) {
  return JSON.parse(
    String(
      vi
        .mocked(api)
        .mock.calls.find(([calledPath, options]) => calledPath === path && options?.method)?.[1]
        ?.body,
    ),
  );
}
it.each([
  ["bulk-edit", "Mass Edit"],
  ["change-indexer", "Change show indexer"],
  ["backlog", "Backlog Overview"],
  ["episode-status", "Episode Overview"],
  ["missing-subtitles", "Missing Subtitles"],
  ["failed-downloads", "Failed Downloads"],
  ["searches", "Manage Searches"],
  ["mass-update", "Mass Update"],
])("ManagementPage %s renders its real feature", async (section, heading) => {
  mount(<ManagementPage section={section!} />);
  expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
  await waitFor(() =>
    expect(
      vi.mocked(api).mock.calls.length + vi.mocked(fetchAll).mock.calls.length,
    ).toBeGreaterThan(0),
  );
  expect(vi.mocked(api).mock.calls.filter(([, options]) => options?.method)).toHaveLength(0);
});
it("episode updates keep matching episode numbers from different shows separate", async () => {
  mount(<EpisodeManagementPage />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select Episode A" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Episode B" }));
  fireEvent.change(screen.getByLabelText("Change to"), { target: { value: "7" } });
  fireEvent.click(screen.getByRole("button", { name: "Update 2 episodes" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "internal/updateEpisodeStatus",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  expect(requestBody("internal/updateEpisodeStatus")).toEqual({
    status: 7,
    shows: [
      { slug: "tvdb1", episodes: ["s01e01"] },
      { slug: "tvmaze2", episodes: ["s01e01"] },
    ],
  });
  expect(await screen.findByText("Processed 2 episodes.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Update 0 episodes" })).toBeDisabled();
});
it("subtitle filtering clears stale selections and sends only the selected language and episodes", async () => {
  mount(<EpisodeManagementPage subtitles />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select Episode A" }));
  await screen.findByRole("option", { name: "English" });
  fireEvent.change(screen.getByLabelText("Missing language"), { target: { value: "eng" } });
  expect(screen.getByRole("button", { name: "Search 0 episodes" })).toBeDisabled();
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select Episode B" }));
  fireEvent.click(screen.getByRole("button", { name: "Search 1 episodes" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "internal/searchMissingSubtitles",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  expect(requestBody("internal/searchMissingSubtitles")).toEqual({
    language: "eng",
    shows: [{ slug: "tvmaze2", episodes: ["s01e01"] }],
  });
});
it("failed-download removal sends selected record IDs and clears selection after changing limits", async () => {
  mount(<FailedDownloadsPage />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select Release A" }));
  fireEvent.click(screen.getByRole("button", { name: "Remove 1 selected records" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "internal/removeFailed",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  expect(requestBody("internal/removeFailed")).toEqual({ remove: [7] });
  await screen.findByText("Selected failed records removed.");
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Release B" }));
  fireEvent.change(screen.getByLabelText("Records"), { target: { value: "250" } });
  expect(screen.getByRole("button", { name: "Remove 0 selected records" })).toBeDisabled();
  await waitFor(() => expect(api).toHaveBeenCalledWith("internal/getFailed?limit=250"));
});
it.each([
  ["Backlog Search:", "search/backlog"],
  ["Daily Search:", "search/daily"],
  ["Propers Search:", "search/proper"],
  ["Subtitle Search:", "search/subtitles"],
])("%s force action sends only an explicit mocked PUT", async (heading, path) => {
  mount(<SearchesPage />);
  const section = (await screen.findByRole("heading", { name: heading })).closest("section")!;
  fireEvent.click(within(section).getByRole("button", { name: "Force" }));
  await waitFor(() => expect(api).toHaveBeenCalledWith(path, { method: "PUT" }));
});
it("search management encodes backlog pause and automatic handler operations independently", async () => {
  mount(<SearchesPage />);
  const backlog = (await screen.findByRole("heading", { name: "Backlog Search:" })).closest(
    "section",
  )!;
  fireEvent.click(within(backlog).getByRole("button", { name: "Pause" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith("search/backlog", expect.objectContaining({ method: "PUT" })),
  );
  expect(requestBody("search/backlog")).toEqual({ options: { paused: true } });
  const handler = screen
    .getByRole("heading", { name: "Automatic Download Handler:" })
    .closest("section")!;
  await waitFor(() => expect(within(handler).getByRole("button", { name: "Force" })).toBeEnabled());
  fireEvent.click(within(handler).getByRole("button", { name: "Force" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "system/operation",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  expect(requestBody("system/operation")).toEqual({ type: "FORCEADH" });
});
it("mass editing sends changed roots and qualities only for selected shows", async () => {
  mount(<MassEditPage />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select First Show" }));
  fireEvent.change(screen.getByLabelText("New location for /tv"), { target: { value: "/new/tv" } });
  const options = await screen.findAllByRole("option", { name: "HD" });
  (options[0] as HTMLOptionElement).selected = true;
  fireEvent.change(screen.getByLabelText("Allowed qualities"));
  fireEvent.click(screen.getByRole("button", { name: "Save settings for 1 shows" }));
  await waitFor(() => expect(api).toHaveBeenCalledWith("massedit", expect.anything()));
  expect(requestBody("massedit")).toMatchObject({
    shows: ["tvdb1"],
    options: {
      qualities: { allowed: [4], preferred: [] },
      rootDirs: [{ old: "/tv", new: "/new/tv" }],
      languageKeep: true,
      anime: null,
    },
  });
});
it("mass updates reset destructive confirmation whenever the selected operations change", async () => {
  mount(<MassUpdatePage />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Delete files First Show" }));
  expect(screen.getByRole("button", { name: "Trigger Actions" })).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: /I confirm removal/ }));
  expect(screen.getByRole("button", { name: "Trigger Actions" })).toBeEnabled();
  fireEvent.click(screen.getByRole("checkbox", { name: "Delete files Second Show" }));
  expect(screen.getByRole("button", { name: "Trigger Actions" })).toBeDisabled();
  expect(vi.mocked(api).mock.calls.filter(([path]) => path === "massupdate")).toHaveLength(0);
});
it.each([EpisodeManagementPage, FailedDownloadsPage, SearchesPage])(
  "%s renders failed requests as errors",
  async (Component) => {
    vi.mocked(api).mockRejectedValue(new Error("Fixture management unavailable"));
    mount(<Component />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Fixture management unavailable");
  },
);

it("uses the native properFinder scheduler state instead of showing an idle task", async () => {
  vi.mocked(api).mockResolvedValue({
    schedulers: [{ key: "properFinder", isEnabled: true, isActive: true, nextRun: 180000 }],
  });
  mount(<SearchesPage />);
  const section = (await screen.findByRole("heading", { name: "Propers Search:" })).closest(
    "section",
  )!;
  await waitFor(() => expect(within(section).getByText("Currently running")).toBeInTheDocument());
  expect(within(section).getByText(/Next run: 3 min/)).toBeInTheDocument();
});

it("backlog groups shows and targets only the selected episode for automatic and manual searches", async () => {
  const fallback = vi.mocked(api).getMockImplementation()!;
  vi.mocked(api).mockImplementation(async (path, options) => {
    if (path.startsWith("internal/getEpisodeBacklog"))
      return [
        {
          slug: "tvdb1",
          name: "First Show",
          episodeCount: { wanted: 1, quality: 1 },
          episodes: [
            {
              slug: "s02e03",
              season: 2,
              episode: 3,
              name: "Wanted episode",
              statusString: "Wanted",
            },
            {
              slug: "s02e04",
              season: 2,
              episode: 4,
              name: "Downloaded episode",
              statusString: "Downloaded",
            },
          ],
        },
      ];
    return fallback(path, options);
  });
  mount(<ManagementPage section="backlog" />);
  await screen.findByText("Wanted episode");
  expect(screen.getByRole("link", { name: "First Show" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvdb1",
  );
  expect(screen.getByRole("link", { name: "Edit Show" })).toHaveAttribute(
    "href",
    "/home/editShow?showslug=tvdb1",
  );
  expect(screen.getByRole("link", { name: "Manual search s02e03" })).toHaveAttribute(
    "href",
    "/home/snatchSelection?showslug=tvdb1&season=2&episode=3&manual_search_type=episode",
  );
  expect(screen.queryByRole("button", { name: "Next" })).not.toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Archive episode" })).toHaveLength(1);
  const scroll = vi.fn();
  document.getElementById("show-tvdb1")!.scrollIntoView = scroll;
  fireEvent.change(screen.getByLabelText("Jump to Show"), { target: { value: "tvdb1" } });
  expect(scroll).toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Search s02e03" }));
  await waitFor(() =>
    expect(requestBody("search/backlog")).toEqual({ showSlug: "tvdb1", episodes: ["s02e03"] }),
  );
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Archive episode" })).toBeEnabled(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Archive episode" }));
  await waitFor(() =>
    expect(requestBody("series/tvdb1/episodes")).toEqual({ s02e04: { status: 6 } }),
  );
});
