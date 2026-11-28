import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { api, clearSession, webRequest } from "../../lib/api";
import { TwitterConnection } from "./TwitterConnection";
import { ApiKeyGeneration } from "./ApiKeyGeneration";
import { NmjDiscovery } from "./NmjDiscovery";
import { PushbulletDevices } from "./PushbulletDevices";

vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn(), clearSession: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api).mockResolvedValue({});
});
function mount(element: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  client.setQueryData(["configuration"], {});
  render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
  expect(webRequest).not.toHaveBeenCalled();
  expect(api).not.toHaveBeenCalled();
  return client;
}

it("Twitter authorization is explicit and verifies an encoded key before refreshing saved settings", async () => {
  vi.mocked(webRequest)
    .mockResolvedValueOnce("https://api.twitter.com/oauth/authorize?token=fixture")
    .mockResolvedValueOnce("Key verification successful");
  const client = mount(<TwitterConnection />);
  fireEvent.click(screen.getByRole("button", { name: "Request Authorization" }));
  const authorize = await screen.findByRole("link", { name: "Authorize Medusa on Twitter" });
  expect(authorize).toHaveAttribute(
    "href",
    "https://api.twitter.com/oauth/authorize?token=fixture",
  );
  expect(authorize).toHaveAttribute("rel", "noopener noreferrer");
  fireEvent.change(screen.getByLabelText("Twitter authorization key"), {
    target: { value: "  fixture &+ key  " },
  });
  fireEvent.click(screen.getByRole("button", { name: "Verify Key" }));
  expect(await screen.findByText("Key verification successful")).toBeInTheDocument();
  expect(webRequest).toHaveBeenNthCalledWith(1, "home/twitterStep1");
  const url = new URL(String(vi.mocked(webRequest).mock.calls[1]?.[0]), "http://fixture/");
  expect(url.pathname).toBe("/home/twitterStep2");
  expect(url.searchParams.get("key")).toBe("fixture &+ key");
  expect(client.getQueryState(["configuration"])?.isInvalidated).toBe(true);
});

it("Twitter never renders a returned script URL as an authorization link", async () => {
  vi.mocked(webRequest).mockResolvedValue("javascript:alert('fixture')");
  mount(<TwitterConnection />);
  fireEvent.click(screen.getByRole("button", { name: "Request Authorization" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("javascript:");
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
});

it("API key replacement requires confirmation and refreshes the browser session after saving", async () => {
  const key = "1234567890abcdef1234567890abcdef";
  vi.mocked(webRequest).mockResolvedValue(key);
  mount(<ApiKeyGeneration />);
  fireEvent.click(screen.getByRole("button", { name: "Generate new API key" }));
  expect(webRequest).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("button", { name: "Replace API key" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Generate new API key" }));
  fireEvent.click(screen.getByRole("button", { name: "Replace API key" }));
  expect(await screen.findByText("A new API key has been saved.")).toBeInTheDocument();
  expect(webRequest).toHaveBeenCalledWith("config/general/generate_api_key");
  expect(api).toHaveBeenCalledWith("config/main", {
    method: "PATCH",
    body: JSON.stringify({ webInterface: { apiKey: key } }),
  });
  expect(clearSession).toHaveBeenCalledOnce();
});

it("an invalid generated key cannot replace the existing API key", async () => {
  vi.mocked(webRequest).mockResolvedValue("invalid");
  mount(<ApiKeyGeneration />);
  fireEvent.click(screen.getByRole("button", { name: "Generate new API key" }));
  fireEvent.click(screen.getByRole("button", { name: "Replace API key" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("valid API key");
  expect(api).not.toHaveBeenCalled();
  expect(clearSession).not.toHaveBeenCalled();
});

it.each([1, 2] as const)(
  "NMJ version %s discovers saved host settings and saves only returned fields",
  async (version) => {
    vi.mocked(webRequest).mockResolvedValue(
      JSON.stringify({
        message: "Fixture database found",
        database: "/disk/database.db",
        mount: "/mnt/media",
      }),
    );
    const key = version === 1 ? "nmj" : "nmjv2";
    mount(
      <NmjDiscovery
        version={version}
        config={{ notifiers: { [key]: { host: "fixture-host:8008", dbloc: "network" } } }}
      />,
    );
    if (version === 2)
      fireEvent.change(screen.getByLabelText("Database instance"), { target: { value: "2" } });
    fireEvent.click(
      screen.getByRole("button", {
        name: version === 1 ? "Get NMJ Settings" : "Find NMJv2 Database",
      }),
    );
    expect(await screen.findByText("Fixture database found")).toBeInTheDocument();
    const url = new URL(String(vi.mocked(webRequest).mock.calls[0]?.[0]), "http://fixture/");
    expect(url.pathname).toBe(version === 1 ? "/home/settingsNMJ" : "/home/settingsNMJv2");
    expect(Object.fromEntries(url.searchParams)).toEqual(
      version === 1
        ? { host: "fixture-host:8008" }
        : { host: "fixture-host:8008", dbloc: "network", instance: "2" },
    );
    expect(api).not.toHaveBeenCalled();
    fireEvent.click(
      screen.getByRole("button", {
        name: `Save discovered ${version === 1 ? "NMJ" : "NMJv2"} settings`,
      }),
    );
    await waitFor(() => expect(api).toHaveBeenCalledOnce());
    expect(JSON.parse(String(vi.mocked(api).mock.calls[0]?.[1]?.body))).toEqual({
      notifiers: {
        [key]: { database: "/disk/database.db", ...(version === 1 ? { mount: "/mnt/media" } : {}) },
      },
    });
  },
);

it("Pushbullet lists active devices and saves the device ID without overwriting its API key", async () => {
  vi.mocked(webRequest).mockResolvedValue({
    devices: [
      { iden: "active-id", nickname: "My phone", active: true },
      { iden: "inactive-id", nickname: "Old phone", active: false },
    ],
  });
  mount(
    <PushbulletDevices
      config={{ notifiers: { pushbullet: { api: "fixture & key", device: "" } } }}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Refresh Pushbullet devices" }));
  expect(await screen.findByRole("option", { name: "My phone" })).toHaveValue("active-id");
  expect(screen.queryByRole("option", { name: "Old phone" })).not.toBeInTheDocument();
  const url = new URL(String(vi.mocked(webRequest).mock.calls[0]?.[0]), "http://fixture/");
  expect(url.pathname).toBe("/home/getPushbulletDevices");
  expect(url.searchParams.get("api")).toBe("fixture & key");
  fireEvent.change(screen.getByLabelText("Pushbullet device"), { target: { value: "active-id" } });
  fireEvent.click(screen.getByRole("button", { name: "Save Pushbullet device" }));
  await waitFor(() => expect(api).toHaveBeenCalledOnce());
  expect(JSON.parse(String(vi.mocked(api).mock.calls[0]?.[1]?.body))).toEqual({
    notifiers: { pushbullet: { device: "active-id" } },
  });
});

it("Pushbullet and NMJ discovery remain disabled until their connection settings exist", () => {
  mount(
    <>
      <PushbulletDevices config={{}} />
      <NmjDiscovery version={1} config={{}} />
    </>,
  );
  expect(screen.getByRole("button", { name: "Refresh Pushbullet devices" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Get NMJ Settings" })).toBeDisabled();
});
