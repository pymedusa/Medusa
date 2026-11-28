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
