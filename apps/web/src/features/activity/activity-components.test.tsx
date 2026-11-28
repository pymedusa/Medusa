import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import type { ReactElement } from "react";
import { api } from "../../lib/api";
import { HistoryEvents } from "./HistoryEvents";
import { InfoPage } from "./InfoPage";
import { NewsArticle } from "./NewsArticle";
import { ScheduleCalendar } from "./ScheduleCalendar";
import { ScheduleEpisodeCard } from "./ScheduleEpisodeCard";
import { SystemConfirmation } from "./SystemConfirmation";
import { DataTable } from "./DataTable";

vi.mock("../../lib/api", () => ({ api: vi.fn(), webRoot: "" }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  vi.mocked(api).mockResolvedValue({});
});
function mount(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  client.setQueryData(["library-layout"], {
    dateStyle: "%Y-%m-%d",
    timeStyle: "%H:%M:%S",
    timezoneDisplay: "network",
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
it("history event disclosure preserves each status, provider, release and configured timestamp", async () => {
  mount(
    <HistoryEvents
      events={[
        {
          id: 1,
          statusName: "Downloaded",
          resource: "Fixture release",
          provider: "Fixture provider",
          actionDate: "2026-01-02T03:04:05Z",
        },
        {
          id: 2,
          statusName: "Snatched",
          resource: "Earlier release",
          provider: "Other",
          actionDate: "2026-01-01T03:04:05Z",
        },
      ]}
    />,
  );
  fireEvent.click(await screen.findByText("2 events · Downloaded"));
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
  expect(screen.getAllByRole("listitem")[0]).toHaveTextContent(
    "2026-01-02 03:04:05 — Downloaded — Fixture release (Fixture provider)",
  );
});
it.each(["news", "changes"])(
  "%s sanitizes rich content and refreshes its own native endpoint",
  async (section) => {
    vi.mocked(api).mockResolvedValue(
      '<h2>Fixture release notes</h2><p>Safe text</p><script>bad()</script><img src=x onerror="bad()">',
    );
    mount(<NewsArticle section={section} />);
    expect(
      await screen.findByRole("heading", { name: "Fixture release notes" }),
    ).toBeInTheDocument();
    const article = document.querySelector("article")!;
    expect(article.querySelector("script")).toBeNull();
    expect(article.querySelector("img")).not.toHaveAttribute("onerror");
    const endpoint = section === "news" ? "internal/getNews" : "internal/getChangelog";
    expect(api).toHaveBeenCalledWith(endpoint);
    const before = vi.mocked(api).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(vi.mocked(api).mock.calls.length).toBeGreaterThan(before));
  },
);
it("news fetch failures retain the page heading and expose the error", async () => {
  vi.mocked(api).mockRejectedValue(new Error("News fixture unavailable"));
  mount(<NewsArticle section="news" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("News fixture unavailable");
  expect(screen.getByRole("heading", { name: "Medusa news" })).toBeInTheDocument();
});
it.each(["irc", "news", "changes"])("InfoPage routes %s to its real feature", async (section) => {
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/main" ? { git: { username: "Fixture" } } : "<p>Fixture article</p>",
  );
  mount(<InfoPage section={section} />);
  if (section === "irc") expect(await screen.findByTitle("Medusa IRC channel")).toBeInTheDocument();
  else expect(await screen.findByText("Fixture article")).toBeInTheDocument();
  expect(api).toHaveBeenCalledWith(
    section === "irc"
      ? "config/main"
      : section === "news"
        ? "internal/getNews"
        : "internal/getChangelog",
  );
});
it.each([false, true])(
  "schedule card banner=%s keeps artwork, summary and original search URL",
  async (banner) => {
    mount(
      <ScheduleEpisodeCard
        banner={banner}
        episode={{
          showSlug: "tvdb123",
          showName: "Fixture Show",
          episodeSlug: "s01e02",
          epName: "The Return",
          epPlot: "A fixture plot",
          localAirTime: "2026-01-02T03:04:05Z",
          network: "BBC",
          runtime: 45,
        }}
      />,
    );
    expect(await screen.findByRole("link", { name: "Fixture Show" })).toHaveAttribute(
      "href",
      "/home/displayShow?showslug=tvdb123",
    );
    expect(screen.getByRole("link", { name: "Search" })).toHaveAttribute(
      "href",
      "/home/snatchSelection?showslug=tvdb123&episodes=s01e02",
    );
    expect(document.querySelector("article img")).toHaveAttribute(
      "src",
      `/cache/images/tvdb/123.${banner ? "banner" : "poster"}.jpg`,
    );
    fireEvent.click(screen.getByText("Episode summary"));
    expect(screen.getByText("A fixture plot")).toBeVisible();
    expect(screen.getByText("45 min")).toBeInTheDocument();
  },
);
it("calendar matches episodes to their airdate and supports changing months", async () => {
  const now = new Date();
  const date = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-15`;
  mount(
    <ScheduleCalendar
      episodes={[
        {
          showSlug: "tvdb123",
          showName: "Calendar Show",
          episodeSlug: "s02e01",
          localAirTime: `${date}T12:00:00Z`,
        },
      ]}
    />,
  );
  const link = await screen.findByRole("link", { name: "Calendar Show" });
  expect(link.closest(".schedule-day")?.querySelector("time")).toHaveAttribute("datetime", date);
  fireEvent.click(screen.getByRole("button", { name: "Next month" }));
  expect(screen.queryByRole("link", { name: "Calendar Show" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
  expect(screen.getByRole("link", { name: "Calendar Show" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvdb123",
  );
});
it("system confirmation distinguishes cancellation, disabled state and confirmed operation", async () => {
  const confirm = vi.fn();
  const cancel = vi.fn();
  mount(
    <SystemConfirmation
      label="restart"
      action="RESTART"
      disabled
      onConfirm={confirm}
      onCancel={cancel}
    />,
  );
  expect(
    await screen.findByText("Active connections will close while Medusa restarts."),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
  expect(confirm).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(cancel).toHaveBeenCalledOnce();
});
it("native table header and row checkboxes return stable IDs for all and individual selections", async () => {
  const select = vi.fn();
  mount(
    <DataTable
      data={[
        { id: "one", title: "Alpha" },
        { id: "two", title: "Zulu" },
      ]}
      fields={[{ key: "title", label: "Name" }]}
      caption="Fixture"
      selected={{}}
      onSelectionChange={select}
      rowId={(row) => String(row.id)}
    />,
  );
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select all rows" }));
  expect(select).toHaveBeenLastCalledWith({ one: true, two: true });
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Zulu" }));
  expect(select).toHaveBeenLastCalledWith({ two: true });
});
