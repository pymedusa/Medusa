import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { webRequest } from "../../lib/api";
import { SearchResultsTable } from "./SearchResultsTable";
import type { SearchResult } from "./search-data";

vi.mock("../../lib/api", () => ({ webRequest: vi.fn() }));
const transport = vi.mocked(webRequest);
const gib = 1024 ** 3;
function renderResults(results: SearchResult[]) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <SearchResultsTable results={results} />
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
beforeEach(() => vi.resetAllMocks());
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
  expect(releaseOrder()).toEqual(["Bravo.S01E01", "Charlie.S01E01", "Alpha.S01E01"]);
  expect(screen.getByRole("columnheader", { name: "Seeders" })).toHaveAttribute(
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
  expect(await within(first).findByRole("button", { name: "Sent" })).toBeDisabled();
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
