import { createElement, type AnchorHTMLAttributes } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AppAlerts } from "./AppAlerts";
import { AppFooter } from "./AppFooter";
import { AppShell } from "./AppShell";
import { RootLayout } from "./RootLayout";
import { NotFoundPage } from "./NotFoundPage";
import type { SystemInfo } from "../lib/use-system-info";
const state = vi.hoisted(() => ({
  location: { pathname: "/home/", searchStr: "" },
  configuration: {} as Record<string, unknown>,
  system: undefined as SystemInfo | undefined,
  stats: undefined as
    | {
        shows: { total: number; active: number };
        episodes: { total: number; downloaded: number; snatched: number };
      }
    | undefined,
  notice: "",
  connected: true,
}));
vi.mock("@tanstack/react-router", () => ({
  useRouterState: ({ select }: { select: (value: unknown) => unknown }) =>
    select({ location: state.location }),
  Link: ({ to, ...props }: AnchorHTMLAttributes<HTMLAnchorElement> & { to: string }) =>
    createElement("a", { ...props, href: to }),
  Outlet: () => createElement("article", {}, "Current page"),
}));
vi.mock("../features/settings/useConfiguration", () => ({
  useConfiguration: () => ({ data: state.configuration }),
}));
vi.mock("../lib/use-system-info", () => ({ useSystemInfo: () => ({ data: state.system }) }));
vi.mock("../generated/api", () => ({ useStatsHandlerGet0: () => ({ data: state.stats }) }));
vi.mock("../lib/use-clock", () => ({ useClock: () => "2026-11-28 12:34" }));
vi.mock("../lib/use-live-events", () => ({
  useLiveEvents: () => ({ notice: state.notice, connected: state.connected }),
}));
vi.mock("../lib/api", async (original) => ({
  ...(await original<typeof import("../lib/api")>()),
  sessionToken: vi.fn(async () => "token"),
}));
const clients: QueryClient[] = [];
function mount(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(client);
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}
beforeEach(() => {
  state.location = { pathname: "/home/", searchStr: "" };
  state.configuration = {};
  state.system = undefined;
  state.stats = undefined;
  state.notice = "";
  state.connected = true;
});
afterEach(() => {
  cleanup();
  clients.forEach((client) => client.clear());
  clients.length = 0;
});
it("branch alerts only warn about an explicit non-master branch", () => {
  const { rerender } = render(<AppAlerts />);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  for (const branch of [null, "master"]) {
    state.system = { branch, schedulers: [] };
    rerender(<AppAlerts />);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  }
  state.system = { branch: "develop", schedulers: [] };
  rerender(<AppAlerts />);
  expect(screen.getByRole("alert")).toHaveTextContent("develop");
});
it("the footer handles missing statistics without NaN and shows scheduler states", () => {
  const { rerender } = render(<AppFooter />);
  expect(screen.getByRole("contentinfo")).not.toHaveTextContent(/NaN|Infinity/);
  expect(screen.getByRole("contentinfo")).toHaveTextContent("0 Shows (0 Active)");
  state.stats = {
    shows: { total: 10, active: 7 },
    episodes: { total: 40, downloaded: 10, snatched: 2 },
  };
  state.system = {
    branch: "master",
    memoryUsage: "98 MB",
    memoryPeak: "600 MB",
    schedulers: [
      { key: "dailySearch", nextRun: 3_600_000 },
      { key: "backlog", nextRun: null },
    ],
  };
  rerender(<AppFooter />);
  const footer = screen.getByRole("contentinfo");
  expect(footer).toHaveTextContent("25.0%");
  expect(footer).toHaveTextContent("Daily Search: 1:00:00");
  expect(footer).toHaveTextContent("Backlog Search: Disabled");
  expect(footer).toHaveTextContent("Backend RAM: 98 MB");
  expect(footer).toHaveTextContent("Peak since startup: 600 MB");
  expect(footer).toHaveTextContent("2026-11-28 12:34");
  expect(screen.getByRole("link", { name: "+2" })).toHaveAttribute(
    "href",
    "/manage/episodeStatuses?status=2",
  );
});
it("the footer never presents an unavailable current RAM reading as the peak", () => {
  state.system = { branch: "master", schedulers: [], memoryUsage: "", memoryPeak: "600 MB" };
  const { rerender } = render(<AppFooter />);
  const footer = screen.getByRole("contentinfo");
  expect(footer).not.toHaveTextContent("Backend RAM:");
  expect(footer).toHaveTextContent("Peak since startup: 600 MB");
  state.system = { branch: "master", schedulers: [], memoryUsage: "98 MB" };
  rerender(<AppFooter />);
  expect(footer).toHaveTextContent("Backend RAM: 98 MB");
  expect(footer).not.toHaveTextContent("Peak since startup:");
});
it("shell applies saved wide layout and fanart while retaining a single accessible main", () => {
  state.configuration = {
    main: { randomShowSlug: "tvmaze83" },
    layout: { wide: true, fanartBackground: true, fanartBackgroundOpacity: 0.6 },
  };
  state.notice = "Library refreshed";
  const { container, rerender } = mount(<AppShell />);
  expect(container.querySelector(".app-shell")).toHaveClass("wide-layout");
  expect(container.querySelector(".fanart-background")).toHaveStyle({ opacity: "0.6" });
  expect(screen.getAllByRole("main")).toHaveLength(1);
  expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
  expect(screen.getByText("Library refreshed")).toBeVisible();
  expect(screen.getByText("Current page")).toBeVisible();
  state.configuration = { layout: { wide: false, fanartBackground: false } };
  rerender(
    <QueryClientProvider client={clients[0]!}>
      <AppShell />
    </QueryClientProvider>,
  );
  expect(container.querySelector(".app-shell")).not.toHaveClass("wide-layout");
  expect(container.querySelector(".fanart-background")).toBeNull();
});
it("show pages use their own artwork and remount failed artwork when navigating to another show", () => {
  state.configuration = {
    main: { randomShowSlug: "tvmaze83" },
    layout: { fanartBackground: true },
  };
  state.location = { pathname: "/home/displayShow", searchStr: "?showslug=tvdb12" };
  const { container, rerender } = mount(<AppShell />);
  const image = container.querySelector(".fanart-background img")!;
  expect(image).toHaveAttribute("src", "/cache/images/tvdb/12.fanart.jpg");
  fireEvent.error(image);
  expect(container.querySelector(".fanart-background")).toBeNull();
  state.location.searchStr = "?showslug=tvdb13";
  rerender(
    <QueryClientProvider client={clients[0]!}>
      <AppShell />
    </QueryClientProvider>,
  );
  expect(container.querySelector(".fanart-background img")).toHaveAttribute(
    "src",
    "/cache/images/tvdb/13.fanart.jpg",
  );
});
it("settings pages never display random fanart", () => {
  state.location.pathname = "/config/general/";
  state.configuration = {
    main: { randomShowSlug: "tvmaze83" },
    layout: { fanartBackground: true },
  };
  const { container } = mount(<AppShell />);
  expect(container.querySelector(".fanart-background")).toBeNull();
});
it("root login route bypasses the authenticated shell", () => {
  state.location.pathname = "/login/";
  mount(<RootLayout />);
  expect(screen.getByRole("textbox", { name: "Username" })).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Main navigation" })).not.toBeInTheDocument();
});
it("root protected routes open the shell only after authentication", async () => {
  mount(<RootLayout />);
  expect(screen.getByText("Connecting to Medusa…")).toBeVisible();
  expect(await screen.findByRole("navigation", { name: "Main navigation" })).toBeVisible();
  expect(screen.getByText("Current page")).toBeVisible();
});
it("not-found pages provide a usable return to the unchanged library route", () => {
  render(<NotFoundPage />);
  expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
  expect(screen.getByText("404")).toBeVisible();
  expect(screen.getByRole("link", { name: "Return to library" })).toHaveAttribute("href", "/home/");
});
