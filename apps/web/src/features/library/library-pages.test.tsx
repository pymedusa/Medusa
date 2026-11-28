import { createElement, type AnchorHTMLAttributes } from "react";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import { AddShowPage } from "./AddShowPage";
import { ExistingImport } from "./ExistingImport";
import { RecommendationsPage } from "./RecommendationsPage";
import { SearchPage } from "./SearchPage";
import { ShowPage } from "./ShowPage";
import { exampleShow, renderLibrary } from "./library-test-utils";
const navigate = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", async (original) => ({
  ...(await original<typeof import("../../lib/api")>()),
  api: vi.fn(),
  webRequest: vi.fn(),
}));
vi.mock("../../components/AppLink", () => ({
  AppLink: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => createElement("a", props),
}));
vi.mock("@tanstack/react-router", async (original) => ({
  ...(await original<typeof import("@tanstack/react-router")>()),
  useNavigate: () => navigate,
  useRouterState: ({ select }: { select: (state: { location: { pathname: string } }) => string }) =>
    select({ location: { pathname: "/home/editShow" } }),
}));
vi.mock("@tanstack/react-db", () => ({ useLiveQuery: () => ({ data: [], isLoading: false }) }));
vi.mock("../../lib/collections", () => ({ showsCollection: {} }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
beforeEach(() => {
  vi.resetAllMocks();
  window.history.replaceState({}, "", "/");
  vi.mocked(api).mockImplementation(async (path) => {
    if (path === "config") return { layout: { show: { showListOrder: ["favorites"] } } };
    if (path === "config/main") return { rootDirs: [0, "/tv"] };
    if (path === "config/consts") return { qualities: { values: [] } };
    if (path === "config/layout") return { show: { specials: false } };
    if (path === "series/tvmaze83?detailed=true") return exampleShow;
    return [];
  });
});
it("imports a detected show with its existing directory instead of a new root folder", async () => {
  vi.mocked(api).mockImplementation(async (path) => {
    if (path === "internal/existingSeries")
      return [
        {
          path: "/tv/Example",
          alreadyAdded: false,
          metadata: { indexer: 3, seriesId: 83, seriesName: "Example Show" },
        },
        {
          path: "/tv/Added",
          alreadyAdded: true,
          metadata: { indexer: 3, seriesId: 84, seriesName: "Already there" },
        },
      ];
    if (path === "config/consts") return { qualities: { values: [] } };
    return {};
  });
  const user = userEvent.setup();
  renderLibrary(<AddShowPage mode="existing" />);
  expect(screen.queryByLabelText("Show name or indexer ID")).not.toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Already added" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Import" }));
  expect(screen.getByLabelText("Existing show folder")).toHaveValue("/tv/Example");
  expect(screen.getByLabelText("Show name or indexer ID")).toHaveValue("Example Show");
  await waitFor(() => expect(screen.getByRole("button", { name: "Add to library" })).toBeEnabled());
  await user.click(screen.getByRole("button", { name: "Add to library" }));
  await screen.findByText(/Example Show was queued for addition/);
  const request = vi.mocked(api).mock.calls.find(([path]) => path === "series");
  expect(JSON.parse(String(request?.[1]?.body))).toMatchObject({
    id: { tvmaze: 83 },
    options: { showDir: "/tv/Example" },
  });
  expect(screen.queryByLabelText("Existing show folder")).not.toBeInTheDocument();
});
it("starts new-show search from the original showName query parameter", () => {
  window.history.replaceState({}, "", "/addShows/newShow?showName=Suggested%20Show");
  renderLibrary(<AddShowPage />);
  expect(screen.getByLabelText("Show name or indexer ID")).toHaveValue("Suggested Show");
  expect(screen.getByRole("link", { name: "Back to library" })).toHaveAttribute("href", "/home");
});
it("retries a failed folder scan and displays the empty-folder guidance", async () => {
  let scans = 0;
  vi.mocked(api).mockImplementation(async (path) => {
    if (path === "config/main") return {};
    if (path.startsWith("internal/existingSeries") && ++scans === 1)
      throw new Error("Filesystem unavailable");
    return [];
  });
  const user = userEvent.setup();
  renderLibrary(<ExistingImport onChoose={vi.fn()} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Filesystem unavailable");
  await user.click(screen.getByRole("button", { name: "Rescan folders" }));
  expect(await screen.findByText(/No folders found/)).toBeInTheDocument();
  expect(
    vi.mocked(api).mock.calls.filter(([path]) => path.startsWith("internal/existingSeries")),
  ).toHaveLength(2);
});
it("filters recommended shows, avoids duplicate additions, and refreshes only a selected source", async () => {
  vi.mocked(api).mockResolvedValue([
    { source: 1, seriesId: 1, title: "New Adventure", rating: 8.5, genres: ["Drama"] },
    { source: 1, seriesId: 2, title: "Existing Drama", rating: 9, showInLibrary: true },
  ]);
  const user = userEvent.setup();
  renderLibrary(<RecommendationsPage />);
  expect(screen.getByRole("button", { name: "Refresh source" })).toBeDisabled();
  await screen.findByText("New Adventure");
  expect(screen.getByText("In your library")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Find and add show" })).toHaveAttribute(
    "href",
    "/addShows/newShow?showName=New%20Adventure",
  );
  await user.type(screen.getByLabelText("Filter this page"), "new");
  expect(screen.queryByText("Existing Drama")).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Recommendations from"), "trakt");
  await waitFor(() => expect(api).toHaveBeenCalledWith("recommended/trakt?limit=40&page=1"));
  await user.click(screen.getByRole("button", { name: "Refresh source" }));
  await screen.findByText(/Recommendations refresh queued/);
  expect(api).toHaveBeenCalledWith("recommended/trakt", { method: "POST" });
});
it("preserves manual-search episode parameters and sends a season-pack search after selection", async () => {
  window.history.replaceState(
    {},
    "",
    "/home/snatchSelection?showslug=tvmaze83&season=2&episode=3&manual_search_type=episode",
  );
  const user = userEvent.setup();
  renderLibrary(<SearchPage slug="tvmaze83" />);
  expect(screen.getByLabelText(/Season or episode/)).toHaveValue("s02e03");
  await user.clear(screen.getByLabelText(/Season or episode/));
  await user.type(screen.getByLabelText(/Season or episode/), "s04");
  await user.click(screen.getByRole("button", { name: "Load cached results" }));
  await user.click(screen.getByRole("button", { name: "Search providers for s04" }));
  await screen.findByText(/Search queued/);
  expect(api).toHaveBeenCalledWith("search/manual", {
    method: "PUT",
    body: JSON.stringify({ showSlug: "tvmaze83", options: {}, season: ["s04"] }),
  });
});
it("shows provider errors without pretending the search succeeded", async () => {
  vi.mocked(api).mockImplementation(async (path) => {
    if (path === "providers") throw new Error("Provider access failed");
    return [];
  });
  renderLibrary(<SearchPage slug="tvmaze83" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Provider access failed");
  expect(screen.queryByText(/Search queued/)).not.toBeInTheDocument();
});
it("switches actual show-edit panels while retaining the original return link", async () => {
  const user = userEvent.setup();
  renderLibrary(<ShowPage slug="tvmaze83" mode="edit" />);
  await screen.findByRole("heading", { name: "Edit Show - Example Show" });
  expect(screen.getByRole("link", { name: "Example Show" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvmaze83",
  );
  expect(
    within(screen.getByRole("tabpanel")).getByRole("heading", { name: "Main Settings" }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("tab", { name: "Format" }));
  expect(screen.getByRole("heading", { name: "Format Settings" })).toBeInTheDocument();
  await user.click(screen.getByLabelText("Search templates"));
  await user.click(screen.getByRole("tab", { name: "Advanced" }));
  expect(screen.getByRole("heading", { name: "Alternate show names" })).toBeInTheDocument();
  await user.click(screen.getByRole("tab", { name: "Search Templates" }));
  expect(screen.getByRole("heading", { name: "Search templates" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "Search Templates" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
});
it("reports show loading errors without rendering editable controls", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Database unavailable"));
  renderLibrary(<ShowPage slug="tvmaze83" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Database unavailable");
  expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
});

it("retains unsaved drafts independently across all visited show-edit tabs", async () => {
  const user = userEvent.setup();
  renderLibrary(<ShowPage slug="tvmaze83" mode="edit" />);
  await screen.findByRole("heading", { name: "Main Settings" });
  await user.click(screen.getByRole("tab", { name: "Advanced" }));
  await user.type(screen.getByLabelText("Required words"), "WEB-DL");
  await user.click(screen.getByRole("tab", { name: "Format" }));
  await user.selectOptions(screen.getByLabelText("Display in show lists"), "favorites");
  await user.click(screen.getByLabelText("Search templates"));
  await user.click(screen.getByRole("tab", { name: "Search Templates" }));
  await user.click(screen.getByRole("button", { name: "Add custom template" }));
  await user.clear(screen.getByLabelText("Title"));
  await user.type(screen.getByLabelText("Title"), "Unsaved template");
  await user.click(screen.getByRole("tab", { name: "Advanced" }));
  expect(screen.getByLabelText("Required words")).toHaveValue("WEB-DL");
  expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
  await user.click(screen.getByRole("tab", { name: "Format" }));
  expect(screen.getByLabelText("Display in show lists")).toHaveValue(["favorites"]);
  await user.click(screen.getByRole("tab", { name: "Search Templates" }));
  expect(screen.getByLabelText("Title")).toHaveValue("Unsaved template");
  expect(vi.mocked(api).mock.calls.every(([, options]) => !options?.method)).toBe(true);
});
