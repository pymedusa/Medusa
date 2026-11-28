import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { api } from "../../lib/api";
import { BulkQualityFields } from "./BulkQualityFields";
import { BulkResult } from "./BulkResult";
import { ChangeIndexerFields } from "./ChangeIndexerFields";
import { RootDirectoryFields } from "./RootDirectoryFields";
import { SearchTaskSection } from "./SearchTaskSection";
import { ShowConfigToggle } from "./ShowConfigToggle";

vi.mock("../../lib/api", () => ({ api: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api).mockResolvedValue({});
});
function mount(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  client.setQueryData(["manage-shows"], []);
  client.setQueryData(["shows"], []);
  render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
  return client;
}
it("root directory edits identify the original root and retain other overrides", () => {
  const onChange = vi.fn();
  mount(
    <RootDirectoryFields
      roots={["/tv", "/anime"]}
      overrides={{ "/anime": "/new/anime" }}
      onChange={onChange}
    />,
  );
  expect(screen.getByLabelText("New location for /anime")).toHaveValue("/new/anime");
  fireEvent.change(screen.getByLabelText("New location for /tv"), { target: { value: "/new/tv" } });
  expect(onChange).toHaveBeenCalledWith("/tv", "/new/tv");
});
it("quality selections retain the other quality list and send numeric values", async () => {
  vi.mocked(api).mockResolvedValue({
    qualities: {
      values: [
        { value: 1, name: "SD" },
        { value: 4, name: "HD" },
      ],
    },
  });
  const change = vi.fn();
  mount(<BulkQualityFields value={{ allowed: [], preferred: [4] }} onChange={change} />);
  const choices = await screen.findAllByRole("option", { name: "SD" });
  (choices[0] as HTMLOptionElement).selected = true;
  fireEvent.change(screen.getByLabelText("Allowed qualities"));
  expect(change).toHaveBeenCalledWith({ allowed: [1], preferred: [4] });
});
it("quality loading failures are visible beside the controls", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Quality fixture unavailable"));
  mount(<BulkQualityFields value={{ allowed: [], preferred: [] }} onChange={vi.fn()} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Quality fixture unavailable");
});
it.each([{ errors: 2 }, { shows: { tvdb1: ["Fixture failure"] } }, { totals: { updated: 3 } }])(
  "bulk result distinguishes success, overall errors and per-show failures: %j",
  (result) => {
    mount(<BulkResult result={result} />);
    if ("errors" in result) expect(screen.getByRole("status")).toHaveTextContent("2 errors");
    else if ("shows" in result)
      expect(screen.getByRole("listitem")).toHaveTextContent("tvdb1: Fixture failure");
    else {
      expect(screen.getByRole("status")).toHaveTextContent("submitted");
      expect(screen.getByText("3")).toBeInTheDocument();
    }
  },
);
it("indexer edits keep the untouched identifier and indexer fields", () => {
  const change = vi.fn();
  mount(
    <ChangeIndexerFields
      show={{ title: "Fixture" }}
      choice={{ indexer: "tvdb", identifier: "123" }}
      onChange={change}
    />,
  );
  fireEvent.change(screen.getByLabelText("New indexer for Fixture"), {
    target: { value: "tvmaze" },
  });
  expect(change).toHaveBeenLastCalledWith({ indexer: "tvmaze", identifier: "123" });
  fireEvent.change(screen.getByLabelText("New show ID for Fixture"), { target: { value: "83" } });
  expect(change).toHaveBeenLastCalledWith({ indexer: "tvdb", identifier: "83" });
});
it("disabled search tasks cannot be forced while pause controls remain explicit", () => {
  const force = vi.fn();
  const pause = vi.fn();
  mount(
    <SearchTaskSection
      title="Daily Search"
      scheduler={{ isEnabled: false, nextRun: 60001 }}
      disabled={false}
      onForce={force}
      onPause={pause}
    />,
  );
  expect(screen.getByRole("button", { name: "Force" })).toBeDisabled();
  expect(screen.getByText("Disabled")).toBeInTheDocument();
  expect(screen.getByText("Next run: 2 min")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Force" }));
  expect(force).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Pause" }));
  expect(pause).toHaveBeenCalledOnce();
});
it("paused search tasks expose unpause and enabled tasks can be forced", () => {
  const force = vi.fn();
  const pause = vi.fn();
  mount(
    <SearchTaskSection title="Backlog" paused disabled={false} onForce={force} onPause={pause} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Unpause" }));
  fireEvent.click(screen.getByRole("button", { name: "Force" }));
  expect(pause).toHaveBeenCalledOnce();
  expect(force).toHaveBeenCalledOnce();
});
it("show toggles PATCH one configuration flag and invalidate both show collections", async () => {
  const client = mount(
    <ShowConfigToggle
      show={{ title: "Fixture", id: { slug: "tvdb123" }, config: { paused: false } }}
      option="paused"
      label="Paused"
    />,
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "Paused Fixture" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "series/tvdb123",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ config: { paused: true } }),
      }),
    ),
  );
  await waitFor(() => expect(client.getQueryState(["manage-shows"])?.isInvalidated).toBe(true));
  expect(client.getQueryState(["shows"])?.isInvalidated).toBe(true);
});
it("failed show toggles preserve the server value and show the error", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Fixture update rejected"));
  mount(
    <ShowConfigToggle
      show={{ title: "Fixture", id: { slug: "tvdb123" }, config: { paused: false } }}
      option="paused"
      label="Paused"
    />,
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "Paused Fixture" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Fixture update rejected");
  expect(screen.getByRole("checkbox", { name: "Paused Fixture" })).not.toBeChecked();
});
