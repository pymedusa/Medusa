import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { api } from "../../lib/api";
import { ProviderActions } from "./ProviderActions";
import { ProvidersPage } from "./ProvidersPage";
import { ProwlarrImport } from "./ProwlarrImport";

vi.mock("../../lib/api", () => ({ api: vi.fn() }));
afterEach(cleanup);
beforeEach(() => vi.resetAllMocks());
function mount(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
  return client;
}

it("tests a provider only when requested, disables duplicate requests, and reports failure", async () => {
  let reject!: (error: Error) => void;
  vi.mocked(api).mockReturnValue(
    new Promise((_resolve, fail) => {
      reject = fail;
    }),
  );
  mount(<ProviderActions provider={{ id: "fixture", subType: "newznab", default: true }} />);
  expect(api).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Test Provider" }));
  expect(await screen.findByRole("button", { name: "Testing…" })).toBeDisabled();
  expect(api).toHaveBeenCalledWith("providers/internal/operation", {
    method: "POST",
    body: JSON.stringify({ type: "TESTPROVIDER", providerId: "fixture" }),
  });
  reject(new Error("Provider unavailable"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Provider unavailable");
  expect(screen.getByRole("button", { name: "Test Provider" })).toBeEnabled();
});

it("removes only custom providers and invalidates their cached list", async () => {
  vi.mocked(api).mockResolvedValue({});
  const client = mount(
    <ProviderActions provider={{ id: "custom", subType: "torznab", default: false }} />,
  );
  client.setQueryData(["providers"], []);
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(client.getQueryState(["providers"])?.isInvalidated).toBe(true));
  expect(api).toHaveBeenCalledWith("providers/torznab/custom", { method: "DELETE" });
});

it("filters a provider tab by protocol and switches the editor without writing", async () => {
  vi.mocked(api).mockResolvedValue([
    {
      id: "first",
      name: "First",
      subType: "newznab",
      config: { enabled: true, apikey: "first-key" },
    },
    {
      id: "second",
      name: "Second",
      subType: "newznab",
      config: { enabled: false, apikey: "second-key" },
    },
    { id: "torrent", name: "Torrent", subType: "torznab", config: { enabled: true } },
  ]);
  mount(<ProvidersPage tab="custom_newznab_providers" />);
  expect(screen.getByText("Loading providers…")).toBeInTheDocument();
  const select = await screen.findByLabelText("Select Provider");
  expect(select).toHaveValue("first");
  expect(screen.queryByRole("option", { name: "Torrent" })).not.toBeInTheDocument();
  expect(screen.getByDisplayValue("first-key")).toBeInTheDocument();
  fireEvent.change(select, { target: { value: "second" } });
  expect(screen.getByDisplayValue("second-key")).toBeInTheDocument();
  expect(screen.queryByDisplayValue("first-key")).not.toBeInTheDocument();
  expect(api).toHaveBeenCalledExactlyOnceWith("providers");
});

it("reports provider list errors instead of showing an empty editor", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Cannot load providers"));
  mount(<ProvidersPage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Cannot load providers");
  expect(screen.queryByLabelText("Select Provider")).not.toBeInTheDocument();
});

it("requires saved Prowlarr credentials before discovery", () => {
  mount(<ProwlarrImport config={{}} />);
  expect(screen.getByRole("button", { name: "Load Prowlarr indexers" })).toBeDisabled();
  expect(api).not.toHaveBeenCalled();
});

it.each([
  ["torrent", "torznab"],
  ["usenet", "newznab"],
])(
  "imports %s indexers as %s without sending credentials to the add endpoint",
  async (protocol, subType) => {
    vi.mocked(api).mockImplementation(async (path) =>
      path.endsWith("/operation") ? [{ id: 42, name: "Fixture", protocol }] : {},
    );
    const client = mount(
      <ProwlarrImport
        config={{
          providers: { prowlarr: { url: "https://fixture.invalid", apikey: "secret-fixture" } },
        }}
      />,
    );
    client.setQueryData(["providers"], []);
    expect(api).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Load Prowlarr indexers" }));
    fireEvent.click(await screen.findByRole("button", { name: "Add indexer" }));
    expect(
      await screen.findByText("Indexer added. Enable it in the provider list."),
    ).toBeInTheDocument();
    expect(api).toHaveBeenCalledWith("providers/prowlarr", {
      method: "POST",
      body: JSON.stringify({ id: 42, name: "Fixture", subType }),
    });
    expect(client.getQueryState(["providers"])?.isInvalidated).toBe(true);
  },
);
