import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, webRequest } from "../../lib/api";
import { SearchResultsTable } from "./SearchResultsTable";
import { exampleShow } from "./library-test-utils";
import type { LibraryShow } from "./library-data";
import type { SearchResult } from "./search-data";

vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
const transport = vi.mocked(webRequest);
const gib = 1024 ** 3;
function renderResults(results: SearchResult[], show?: LibraryShow) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <SearchResultsTable results={results} show={show} />
    </QueryClientProvider>,
  );
}
function releaseOrder() {
  return screen
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("cell")[0]?.textContent);
}
const base = {
  identifier: "shared-release",
  quality: 4,
  provider: { id: "provider-a", name: "Provider A" },
};
beforeEach(() => {
  vi.resetAllMocks();
  for (const cookie of document.cookie.split("; "))
    document.cookie = `${cookie.split("=")[0]}=;path=/;max-age=0`;
  vi.mocked(api).mockResolvedValue({ qualities: { values: [{ value: 4, name: "HD TV" }] } });
});
afterEach(cleanup);

it("sorts seeders and byte sizes numerically and filters release names only", async () => {
  const user = userEvent.setup();
  renderResults([
    { ...base, identifier: "alpha", release: "Alpha.S01E01", size: 10 * gib, seeders: 9 },
    {
      ...base,
      identifier: "bravo",
      release: "Bravo.S01E01",
      size: 2 * gib,
      seeders: 100,
      provider: { id: "alpha-provider", name: "Alpha provider" },
    },
    { ...base, identifier: "charlie", release: "Charlie.S01E01", size: 50 * gib, seeders: 20 },
  ]);
  await user.selectOptions(screen.getByLabelText("Sort"), "seeders");
  expect(releaseOrder()).toEqual(["Bravo.S01E01", "Charlie.S01E01", "Alpha.S01E01"]);
  expect(screen.getByRole("columnheader", { name: "Seeds" })).toHaveAttribute(
    "aria-sort",
    "descending",
  );
  await user.selectOptions(screen.getByLabelText("Sort"), "size");
  expect(releaseOrder()).toEqual(["Charlie.S01E01", "Alpha.S01E01", "Bravo.S01E01"]);
  await user.selectOptions(screen.getByLabelText("Sort"), "release");
  expect(releaseOrder()).toEqual(["Alpha.S01E01", "Bravo.S01E01", "Charlie.S01E01"]);
  await user.type(screen.getByLabelText("Filter releases"), "ALPHA");
  expect(releaseOrder()).toEqual(["Alpha.S01E01"]);
  expect(transport).not.toHaveBeenCalled();
});

it("keeps matching provider-local identifiers independently downloadable after sorting and filtering", async () => {
  transport.mockResolvedValue({ result: "success" });
  const user = userEvent.setup();
  renderResults([
    { ...base, release: "First.Release", size: 2 * gib, seeders: 100 },
    {
      ...base,
      release: "Second.Release",
      size: 10 * gib,
      seeders: 9,
      provider: { id: "provider-b", name: "Provider B" },
    },
  ]);
  const first = screen.getByRole("row", { name: /First.Release/ });
  await user.click(within(first).getByRole("button", { name: "Download" }));
  await screen.findByRole("button", { name: "Sent" });
  expect(
    within(screen.getByRole("row", { name: /First.Release/ })).getByRole("button", {
      name: "Sent",
    }),
  ).toBeDisabled();
  const second = screen.getByRole("row", { name: /Second.Release/ });
  expect(within(second).getByRole("button", { name: "Download" })).toBeEnabled();
  expect(transport).toHaveBeenCalledExactlyOnceWith(
    "home/pickManualSearch?provider=provider-a&identifier=shared-release",
  );

  await user.selectOptions(screen.getByLabelText("Sort"), "size");
  await user.type(screen.getByLabelText("Filter releases"), "Second");
  await user.click(screen.getByRole("button", { name: "Download" }));
  expect(await screen.findByRole("button", { name: "Sent" })).toBeDisabled();
  expect(transport).toHaveBeenNthCalledWith(
    2,
    "home/pickManualSearch?provider=provider-b&identifier=shared-release",
  );
  await user.clear(screen.getByLabelText("Filter releases"));
  expect(screen.getAllByRole("button", { name: "Sent" })).toHaveLength(2);
});

it("restores quality ordering, release metadata, per-column filters and saved visibility", async () => {
  const user = userEvent.setup();
  const rows = [
    {
      ...base,
      release: "Low",
      quality: 1,
      size: gib,
      seeders: 100,
      releaseGroup: "One",
      leechers: 2,
      dateAdded: "2026-11-01T10:00:00Z",
      pubdate: "2026-10-31T10:00:00Z",
      time: "2026-11-02T10:00:00Z",
    },
    {
      ...base,
      identifier: "high",
      release: "High",
      quality: 4,
      size: gib,
      seeders: 1,
      releaseGroup: "Two",
      leechers: 3,
    },
  ];
  const view = renderResults(rows);
  expect(releaseOrder()).toEqual(["High", "Low"]);
  for (const name of ["Quality", "Group", "Peers", "Added", "Published", "Updated"])
    expect(screen.getByRole("columnheader", { name })).toBeInTheDocument();
  await user.type(screen.getByLabelText("Filter group"), "Two");
  expect(releaseOrder()).toEqual(["High"]);
  await user.clear(screen.getByLabelText("Filter group"));
  await user.selectOptions(screen.getByLabelText("Filter quality"), "1");
  expect(releaseOrder()).toEqual(["Low"]);
  await user.click(screen.getByText("Columns"));
  await user.click(screen.getByRole("checkbox", { name: "Peers" }));
  expect(screen.queryByRole("columnheader", { name: "Peers" })).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Rows per page"), "25");
  view.unmount();
  renderResults(rows);
  expect(screen.queryByRole("columnheader", { name: "Peers" })).not.toBeInTheDocument();
  expect(screen.getByLabelText("Rows per page")).toHaveValue("25");
});
it("explains release-word exclusions and manages anime groups without downloading", async () => {
  vi.mocked(api).mockImplementation(async (path) =>
    path === "config/search"
      ? { filters: { ignored: ["CAM"], required: ["WEB"], undesired: ["dubbed"] } }
      : { qualities: { values: [] } },
  );
  const user = userEvent.setup();
  renderResults(
    [{ ...base, release: "Example.CAM.dubbed", releaseGroup: "MyGroup", size: gib, seeders: 1 }],
    {
      ...exampleShow,
      config: { anime: true, release: { whitelist: ["Existing"], blacklist: [] } },
    },
  );
  expect(
    await screen.findByLabelText(
      "Ignored words: CAM; Missing required words: WEB; Undesired words: dubbed",
    ),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Manage release group MyGroup" }));
  await user.click(screen.getByRole("button", { name: "Add to whitelist" }));
  await vi.waitFor(() =>
    expect(api).toHaveBeenCalledWith("series/tvmaze83", {
      method: "PATCH",
      body: JSON.stringify({ config: { release: { whitelist: ["Existing", "MyGroup"] } } }),
    }),
  );
  expect(transport).not.toHaveBeenCalled();
});
