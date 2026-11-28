import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api, webRequest } from "../../lib/api";
import { SettingsSection } from "./SettingsSection";
import type { ConfigObject } from "./configuration";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api).mockResolvedValue({});
});
function mount(section: string, tab: string, configuration: ConfigObject = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["configuration"], configuration);
  render(
    <QueryClientProvider client={client}>
      <SettingsSection
        section={section}
        tab={tab}
        title="Fixture settings"
        configuration={configuration}
      />
    </QueryClientProvider>,
  );
}
it("subtitle provider controls replace the raw services field and save the native service payload", async () => {
  mount("subtitles", "subtitles_plugin", {
    subtitles: { services: [{ id: "fixture", name: "Fixture subtitles", enabled: false }] },
  });
  fireEvent.click(screen.getByRole("checkbox", { name: "Fixture subtitles" }));
  fireEvent.click(screen.getByRole("button", { name: "Save provider order" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith("config/main", expect.objectContaining({ method: "PATCH" })),
  );
  const options = vi.mocked(api).mock.calls[0]?.[1];
  expect(JSON.parse(String(options?.body))).toEqual({
    subtitles: { services: [{ id: "fixture", name: "Fixture subtitles", enabled: true }] },
  });
  expect(screen.queryByRole("textbox", { name: "Services" })).not.toBeInTheDocument();
});
it("Prowlarr composition includes connection fields and discovery but no manual add-provider form", () => {
  mount("providers", "custom_prowlarr_providers", {
    main: { providers: { prowlarr: { url: "https://fixture.invalid", apikey: "fixture-key" } } },
  });
  expect(screen.getByDisplayValue("https://fixture.invalid")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Load Prowlarr indexers" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Add provider" })).not.toBeInTheDocument();
  expect(api).not.toHaveBeenCalled();
});
it("device notifications expose device discovery without a duplicate raw device field", () => {
  mount("notifications", "devices", {
    notifiers: { pushbullet: { api: "fixture-key", device: "" } },
  });
  expect(screen.getByRole("button", { name: "Refresh Pushbullet devices" })).toBeEnabled();
  expect(screen.getAllByLabelText("Pushbullet device")).toHaveLength(1);
  expect(webRequest).not.toHaveBeenCalled();
});

it("previews unsaved naming patterns and multi-episode choices without saving configuration", async () => {
  vi.mocked(webRequest).mockImplementation(async (path) =>
    path.includes("isNamingValid") ? "valid" : "Fixture result",
  );
  mount("postProcessing", "Episode Naming", {
    postprocessing: {
      naming: {
        pattern: "%SN - %EN",
        patternAnime: "%SN - %AB",
        multiEp: 1,
        animeMultiEp: 2,
        animeNamingType: 1,
      },
      multiEpStrings: { 1: "Repeat", 2: "Extend" },
    },
  });
  fireEvent.change(screen.getByLabelText("Naming pattern"), {
    target: { value: "%SN - Draft %EN" },
  });
  fireEvent.change(screen.getByLabelText("Multi-episode style"), { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "Preview naming" }));
  expect(await screen.findByText("Valid pattern")).toBeInTheDocument();
  const url = new URL(String(vi.mocked(webRequest).mock.calls[0]?.[0]), "https://fixture.invalid/");
  expect(url.searchParams.get("pattern")).toBe("%SN - Draft %EN");
  expect(url.searchParams.get("multi")).toBe("2");
  expect(api).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Show type"), { target: { value: "anime" } });
  expect(screen.queryByText("Valid pattern")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Preview naming" }));
  await waitFor(() => expect(webRequest).toHaveBeenCalledTimes(4));
  const anime = new URL(
    String(vi.mocked(webRequest).mock.calls[2]?.[0]),
    "https://fixture.invalid/",
  );
  expect(anime.searchParams.get("pattern")).toBe("%SN - %AB");
  expect(anime.searchParams.get("multi")).toBe("2");
  expect(anime.searchParams.get("anime_type")).toBe("1");
});
