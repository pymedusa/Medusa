import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useLiveQuery } from "@tanstack/react-db";
import { api } from "../../lib/api";
import { ShowSelector } from "./ShowSelector";
import { showSelectorOptions } from "./show-selector-options";
const { navigate, route } = vi.hoisted(() => ({
  navigate: vi.fn(),
  route: { pathname: "/home/displayShow" },
}));
vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => navigate,
  useRouterState: ({ select }: { select: (state: { location: { pathname: string } }) => string }) =>
    select({ location: route }),
}));
vi.mock("@tanstack/react-db", () => ({ useLiveQuery: vi.fn() }));
vi.mock("../../lib/collections", () => ({ showsCollection: {} }));
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
const shows = [
  {
    id: { slug: "tvdb1" },
    title: "The Apple",
    config: { location: "/tv/apple", showLists: ["favorites"] },
  },
  {
    id: { slug: "tvdb2" },
    title: "Banana",
    config: { location: "/tv/banana", showLists: ["FAVORITES"] },
  },
  {
    id: { slug: "tvdb3" },
    title: "An Zebra",
    config: { location: "/tv/zebra", showLists: ["Favorites"] },
  },
  {
    id: { slug: "tvdb4" },
    title: "Orphan",
    config: { location: "/tv/orphan", showLists: ["Deleted list"] },
  },
  {
    id: { slug: "tvdb5" },
    title: "Animation",
    config: { location: "/tv/animation", showLists: ["Anime"] },
  },
  {
    id: { slug: "tvdb6" },
    title: "Other folder",
    config: { location: "/other/show", showLists: ["Favorites"] },
  },
];
const layout = {
  sortArticle: false,
  selectedRootIndex: 0,
  show: { showListOrder: ["Anime", "Favorites", "Empty"] },
};
afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
  route.pathname = "/home/displayShow";
  vi.mocked(useLiveQuery).mockReturnValue({
    data: shows,
    isLoading: false,
    isLoadingError: false,
  } as unknown as ReturnType<typeof useLiveQuery>);
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/layout" ? layout : { rootDirs: [0, "/tv", "/other"] },
  );
});
function renderSelector() {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <ShowSelector slug="tvdb1" />
    </QueryClientProvider>,
  );
}
it("restores configured groups, uncategorized shows and article sorting with root filtering", async () => {
  const user = userEvent.setup();
  renderSelector();
  await user.click(screen.getByRole("combobox", { name: "Select show" }));
  await user.clear(screen.getByRole("combobox", { name: "Select show" }));
  const favorites = await screen.findByRole("group", { name: "Favorites" });
  expect(screen.getAllByRole("group").map((group) => group.getAttribute("aria-label"))).toEqual([
    "Anime",
    "Favorites",
    "uncategorized",
  ]);
  expect(
    within(favorites)
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual(["The Apple", "Banana", "An Zebra"]);
  expect(screen.queryByRole("option", { name: "Other folder" })).not.toBeInTheDocument();
  expect(
    within(screen.getByRole("group", { name: "uncategorized" })).getByRole("option", {
      name: "Orphan",
    }),
  ).toBeInTheDocument();
  expect(
    showSelectorOptions(shows, { ...layout, sortArticle: true }, ["/tv", "/other"])[1]?.shows.map(
      (show) => show.title,
    ),
  ).toEqual(["An Zebra", "Banana", "The Apple"]);
});
it.each(["displayShow", "editShow"])(
  "keeps the original %s route when selecting another show",
  async (mode) => {
    route.pathname = `/home/${mode}`;
    const user = userEvent.setup();
    renderSelector();
    await user.click(screen.getByRole("combobox", { name: "Select show" }));
    await user.clear(screen.getByRole("combobox", { name: "Select show" }));
    await screen.findByRole("group", { name: "Favorites" });
    await user.click(screen.getByRole("option", { name: "Banana" }));
    expect(navigate).toHaveBeenCalledExactlyOnceWith({ to: `/home/${mode}?showslug=tvdb2` });
    expect(vi.mocked(api).mock.calls.every(([, options]) => !options?.method)).toBe(true);
  },
);

it.each([
  { isLoading: true, isLoadingError: false, label: "Loading..." },
  { isLoading: false, isLoadingError: true, label: "Unable to load shows" },
  { isLoading: false, isLoadingError: false, label: "No shows" },
])("disables navigation while showing $label", ({ isLoading, isLoadingError, label }) => {
  vi.mocked(useLiveQuery).mockReturnValue({
    data: [],
    isLoading,
    isLoadingError,
  } as unknown as ReturnType<typeof useLiveQuery>);
  renderSelector();
  expect(screen.getByRole("combobox", { name: "Select show" })).toBeDisabled();
  expect(screen.getByRole("combobox", { name: "Select show" })).toHaveAttribute(
    "placeholder",
    label,
  );
  expect(navigate).not.toHaveBeenCalled();
});
