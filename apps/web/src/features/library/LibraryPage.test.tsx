import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createElement, type ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useLiveQuery } from "@tanstack/react-db";
import { LibraryPage } from "./LibraryPage";
import { showPath } from "./library-data";

vi.mock("@tanstack/react-db", () => ({ useLiveQuery: vi.fn() }));
vi.mock("../../lib/collections", () => ({ showsCollection: {} }));
vi.mock("../../components/AppLink", () => ({
  AppLink: ({ children, ...props }: { children: ReactNode; href: string }) =>
    createElement("a", props, children),
}));
const liveQuery = vi.mocked(useLiveQuery);
afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
});
it("preserves the original empty library controls and add-show URL", () => {
  liveQuery.mockReturnValue({
    data: [],
    isLoading: false,
    isLoadingError: false,
  } as unknown as ReturnType<typeof useLiveQuery>);
  render(<LibraryPage />);
  expect(screen.getByRole("heading", { name: "Show List" })).toBeInTheDocument();
  expect(screen.getByLabelText("Filter Show Name")).toBeInTheDocument();
  expect(screen.getByLabelText("Sort direction")).toHaveValue("ascending");
  expect(screen.getByLabelText("Layout")).toHaveValue("poster");
  expect(screen.getByLabelText("Poster Size")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "here" })).toHaveAttribute("href", "/addShows");
  expect(screen.getByText(/Please add a show/)).toHaveTextContent(
    "Please add a show here to get started",
  );
});
it("switches layout and filters while keeping original show links", async () => {
  liveQuery.mockReturnValue({
    data: [
      { id: { slug: "tvdb123" }, title: "Example Show", network: "Network", config: {} },
      { id: { slug: "tvdb456" }, title: "Other Show", config: {} },
    ],
    isLoading: false,
    isLoadingError: false,
  } as unknown as ReturnType<typeof useLiveQuery>);
  const user = userEvent.setup();
  render(<LibraryPage />);
  await user.selectOptions(screen.getByLabelText("Layout"), "simple");
  await user.type(screen.getByLabelText("Filter Show Name"), "Example");
  expect(screen.getByRole("link", { name: "Example Show" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvdb123",
  );
  expect(screen.queryByRole("link", { name: "Other Show" })).not.toBeInTheDocument();
});
it("shows load errors without pretending the library is empty", () => {
  liveQuery.mockReturnValue({
    data: [],
    isLoading: false,
    isLoadingError: true,
  } as unknown as ReturnType<typeof useLiveQuery>);
  render(<LibraryPage />);
  expect(screen.getByRole("alert")).toHaveTextContent("Could not load your library");
  expect(screen.queryByText(/Please add a show/)).not.toBeInTheDocument();
});
it("retains original manual search route parameters", () => {
  expect(
    showPath("tvdb123", "snatchSelection", {
      season: "2",
      episode: "4",
      manual_search_type: "episode",
    }),
  ).toBe("/home/snatchSelection?showslug=tvdb123&season=2&episode=4&manual_search_type=episode");
});
