import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { ProviderEditor } from "./ProviderEditor";
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api).mockResolvedValue({});
});
function mount() {
  const client = new QueryClient();
  const config = {
    digest: "digest-fixture",
    pin: "pin-fixture",
    pid: "pid-fixture",
    sorting: "seeders",
    ratio: 2.5,
    search: { mode: "sponly", delay: { enabled: true, duration: 120 }, daily: { enabled: true } },
  };
  render(
    <QueryClientProvider client={client}>
      <ProviderEditor provider={{ id: "fixture", name: "Fixture", type: "nzb", config }} />
    </QueryClientProvider>,
  );
  return config;
}
it("offers valid provider options, masks credentials and displays minutes as hours", () => {
  mount();
  expect(screen.getByRole("combobox", { name: "Backlog search mode" })).toHaveValue("sponly");
  expect(screen.getByRole("option", { name: "Season packs only" })).toHaveValue("sponly");
  expect(screen.getByRole("option", { name: "Episodes only" })).toHaveValue("eponly");
  expect(screen.getByRole("combobox", { name: "Sorting results by" })).toHaveValue("seeders");
  for (const label of ["Digest", "Pin", "Pid"])
    expect(screen.getByLabelText(label)).toHaveAttribute("type", "password");
  expect(screen.getByLabelText("Search delay (hours)")).toHaveValue(2);
  expect(screen.getByLabelText("Search delay (hours)")).toHaveAttribute("min", "0.5");
});
it("converts edited hours back to API minutes while preserving the complete configuration", async () => {
  const config = mount();
  fireEvent.change(screen.getByLabelText("Search delay (hours)"), { target: { value: "1.5" } });
  fireEvent.change(screen.getByLabelText("Backlog search mode"), { target: { value: "eponly" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
  await waitFor(() => expect(api).toHaveBeenCalledOnce());
  expect(JSON.parse(String(vi.mocked(api).mock.calls[0]?.[1]?.body))).toEqual({
    ...config,
    search: { ...config.search, mode: "eponly", delay: { enabled: true, duration: 90 } },
  });
});
