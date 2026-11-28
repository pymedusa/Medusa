import { createElement, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { LibraryTable } from "./LibraryTable";
import type { ShowStats } from "./library-data";

vi.mock("../../lib/api", () => ({
  webRoot: "",
  api: vi.fn(async () => ({ qualities: { values: [] } })),
}));
vi.mock("../../components/AppLink", () => ({
  AppLink: ({ children, ...props }: { children: ReactNode; href: string }) =>
    createElement("a", props, children),
}));
const shows = [
  { id: { slug: "tvdb10" }, title: "Show 10", network: "BBC", config: {} },
  { id: { slug: "tvdb2" }, title: "Show 2", network: "FOX", config: {} },
];
const stats: Record<string, ShowStats> = {
  tvdb10: {
    indexerId: 1,
    seriesId: 10,
    epSnatched: 0,
    epDownloaded: 10,
    epTotal: 10,
    seriesSize: 10 * 1024 ** 3,
  },
  tvdb2: {
    indexerId: 1,
    seriesId: 2,
    epSnatched: 0,
    epDownloaded: 2,
    epTotal: 10,
    seriesSize: 2 * 1024 ** 3,
  },
};
function renderTable() {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <LibraryTable shows={shows} stats={stats} />
    </QueryClientProvider>,
  );
}
function titles() {
  return within(screen.getByRole("table"))
    .getAllByRole("link", { name: /^Show / })
    .map((link) => link.textContent);
}
beforeEach(() => {
  for (const cookie of document.cookie.split(";"))
    document.cookie = `${cookie.split("=")[0]?.trim()}=; Max-Age=0; path=/`;
});
afterEach(cleanup);
it("uses natural title and numeric size sorting while keeping legacy show links", async () => {
  const user = userEvent.setup();
  renderTable();
  expect(titles()).toEqual(["Show 2", "Show 10"]);
  expect(screen.getByRole("link", { name: "Show 2" })).toHaveAttribute(
    "href",
    "/home/displayShow?showslug=tvdb2",
  );
  await user.click(screen.getByRole("button", { name: "Show" }));
  expect(titles()).toEqual(["Show 10", "Show 2"]);
  await user.click(screen.getByRole("button", { name: "Size" }));
  const heading = screen.getByRole("columnheader", { name: "Size" });
  if (heading.getAttribute("aria-sort") === "descending")
    await user.click(within(heading).getByRole("button"));
  expect(titles()).toEqual(["Show 2", "Show 10"]);
});
it("filters and hides columns through TanStack state and retains visibility after remount", async () => {
  const user = userEvent.setup();
  const mounted = renderTable();
  await user.type(screen.getByRole("textbox", { name: "Filter Network" }), "fox");
  expect(titles()).toEqual(["Show 2"]);
  await user.clear(screen.getByRole("textbox", { name: "Filter Network" }));
  expect(titles()).toHaveLength(2);
  await user.click(screen.getByText("Columns", { selector: "summary" }));
  await user.click(screen.getByRole("checkbox", { name: "Network" }));
  expect(screen.queryByRole("columnheader", { name: "Network" })).not.toBeInTheDocument();
  mounted.unmount();
  renderTable();
  expect(screen.queryByRole("columnheader", { name: "Network" })).not.toBeInTheDocument();
  expect(titles()).toHaveLength(2);
});
