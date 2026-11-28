import { createElement, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { EpisodesPanel } from "./EpisodesPanel";
import { SeasonNavigation } from "./SeasonNavigation";
import { useSeasonJump } from "./useSeasonJump";
import type { Episode } from "./library-data";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn(), webRoot: "" }));
vi.mock("../../components/AppLink", () => ({
  AppLink: ({ children, ...props }: { children: ReactNode; href: string }) =>
    createElement("a", props, children),
}));
const apiMock = vi.mocked(api);
const fixtures: Episode[] = [
  {
    slug: "s01e01",
    season: 1,
    episode: 1,
    title: "Pilot",
    status: "Downloaded",
    quality: 4,
    file: { size: 1024, name: "Pilot.mkv", location: "/tv/Pilot.mkv" },
    content: { hasNfo: true },
  },
  {
    slug: "s01e02",
    season: 1,
    episode: 2,
    title: "Second",
    status: "Wanted",
    file: { size: 2048 },
  },
  { slug: "s02e01", season: 2, episode: 1, title: "Return", status: "Skipped" },
  { slug: "s00e01", season: 0, episode: 1, title: "Special", status: "Skipped" },
];
function SeasonJumpExample() {
  const navigation = useSeasonJump("tvdb123");
  return (
    <>
      <SeasonNavigation slug="tvdb123" onJump={navigation.jump} />
      <EpisodesPanel slug="tvdb123" seasonJump={navigation.request} />
    </>
  );
}
function setup(episodes = fixtures, navigation = false) {
  apiMock.mockImplementation(async (path, options) => {
    if (options?.method === "PATCH")
      return Object.fromEntries(
        Object.keys(JSON.parse(String(options.body))).map((key) => [key, { status: 200 }]),
      );
    if (path === "config/layout") return { show: { specials: true, pagination: { enable: true } } };
    if (path === "config/consts")
      return {
        qualities: {
          values: [
            { value: 4, name: "HDTV", key: "hdtv" },
            { value: 16, name: "1080p WEB-DL", key: "fullhdwebdl" },
          ],
        },
      };
    if (path.startsWith("series/tvdb123/episodes")) return episodes;
    throw new Error(`Unexpected request ${path}`);
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      {navigation ? (
        <SeasonJumpExample />
      ) : (
        <EpisodesPanel slug="tvdb123" qualities={{ allowed: [4], preferred: [16] }} />
      )}
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
beforeEach(() => {
  vi.resetAllMocks();
  window.history.replaceState(window.history.state, "", "/");
  HTMLElement.prototype.scrollIntoView = vi.fn();
  for (const cookie of document.cookie.split(";"))
    document.cookie = `${cookie.split("=")[0]?.trim()}=; path=/; max-age=0`;
});
afterEach(cleanup);
it("restores season groups, full season totals, named qualities and separate specials without downloads", async () => {
  setup();
  const table = await screen.findByRole("table", { name: "Episodes by season" });
  expect(within(table).getAllByRole("rowgroup")[1]).toHaveTextContent("Season 2");
  expect(
    within(table).getByText("Season contains 2 episodes with total filesize: 3.00 KiB"),
  ).toBeInTheDocument();
  expect(within(table).getByText("HDTV")).toBeInTheDocument();
  expect(within(table).getByText("HDTV")).toHaveClass("episode-quality", "hdtv");
  expect(screen.getByRole("link", { name: "Manual search Season 2" })).toHaveAttribute(
    "href",
    "/home/snatchSelection?showslug=tvdb123&season=2&episode=1&manual_search_type=season",
  );
  expect(screen.getByRole("table", { name: "Special episodes" })).toHaveTextContent("Special");
  expect(document.querySelector('[data-episode="s01e01"]')).toHaveClass("episode-state-allowed");
  expect(
    apiMock.mock.calls.every(([, options]) => !options?.method || options.method === "GET"),
  ).toBe(true);
});
it("uses native table sorting, filtering, visibility and group selection for quality-only updates", async () => {
  const user = setup();
  const table = await screen.findByRole("table", { name: "Episodes by season" });
  const seasonRows = () =>
    [...table.querySelectorAll('[data-episode^="s01"]')].map((row) =>
      row.getAttribute("data-episode"),
    );
  expect(seasonRows()).toEqual(["s01e02", "s01e01"]);
  await user.click(within(table).getByRole("button", { name: /^Episode / }));
  expect(seasonRows()).toEqual(["s01e01", "s01e02"]);
  expect(within(table).queryByLabelText("Filter Title")).not.toBeInTheDocument();
  await user.type(screen.getByLabelText("Search episodes"), "Pilot");
  expect(within(table).queryByLabelText("Select s01e02 Second")).not.toBeInTheDocument();
  await user.clear(screen.getByLabelText("Search episodes"));
  const section = screen.getByRole("region", { name: "Episodes" });
  await user.click(within(section).getByText("Columns", { selector: "summary" }));
  await user.click(within(section).getByRole("checkbox", { name: "File" }));
  expect(within(table).queryByRole("columnheader", { name: /^File/ })).not.toBeInTheDocument();
  expect(document.cookie).toContain("displayShow-File=true");
  await user.click(within(table).getByLabelText("Select Season 1"));
  await user.selectOptions(screen.getByLabelText("Change quality to:"), "16");
  await user.click(screen.getByRole("button", { name: "Apply status" }));
  await screen.findByText("Episode operation completed.");
  const patch = apiMock.mock.calls.find(([, options]) => options?.method === "PATCH");
  expect(JSON.parse(String(patch?.[1]?.body))).toEqual({
    s01e01: { quality: 16 },
    s01e02: { quality: 16 },
  });
});
it("paginates episode rows across seasons and keeps specials outside pagination", async () => {
  const many = Array.from({ length: 55 }, (_, index) => ({
    slug: `s01e${index + 1}`,
    season: 1,
    episode: index + 1,
    title: `Episode ${index + 1}`,
    status: "Wanted",
  }));
  const user = setup([...many, fixtures[3]!]);
  const table = await screen.findByRole("table", { name: "Episodes by season" });
  expect(table.querySelectorAll("[data-episode]")).toHaveLength(50);
  expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Next" }));
  expect(table.querySelectorAll("[data-episode]")).toHaveLength(5);
  expect(
    screen.getByRole("table", { name: "Special episodes" }).querySelectorAll("[data-episode]"),
  ).toHaveLength(1);
  expect(
    within(table).getByText("Season contains 55 episodes with total filesize: 0 B"),
  ).toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Episodes per page"), "100");
  expect(table.querySelectorAll("[data-episode]")).toHaveLength(55);
});
it("filters overview categories and patches watched state only when requested", async () => {
  const user = setup();
  await screen.findByLabelText("Select s01e01 Pilot");
  await user.click(screen.getByRole("checkbox", { name: "Wanted: 1" }));
  expect(screen.queryByLabelText("Select s01e02 Second")).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Mark watched s01e01" }));
  await waitFor(() =>
    expect(apiMock.mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(true),
  );
  const patch = apiMock.mock.calls.find(([, options]) => options?.method === "PATCH");
  expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ s01e01: { watched: true } });
});
it("jumps from season 37 to season 1 across pages and preserves the fragment", async () => {
  const many = Array.from({ length: 74 }, (_, index) => ({
    slug: `s${Math.floor(index / 2) + 1}e${(index % 2) + 1}`,
    season: Math.floor(index / 2) + 1,
    episode: (index % 2) + 1,
    title: `Episode ${index + 1}`,
    status: "Wanted",
  }));
  const user = setup(many, true);
  const table = await screen.findByRole("table", { name: "Episodes by season" });
  expect(within(table).getByText("Season 37")).toBeInTheDocument();
  expect(within(table).queryByText("Season 1")).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Jump to Season"), "1");
  await waitFor(() => expect(within(table).getByText("Season 1")).toBeInTheDocument());
  expect(screen.getByText("Page 2 of 2")).toBeInTheDocument();
  expect(window.location.hash).toBe("#season-1");
  await waitFor(() => expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalled());
  await user.click(screen.getByRole("button", { name: "Previous" }));
  expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();
});
