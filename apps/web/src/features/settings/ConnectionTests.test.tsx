import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { webRequest } from "../../lib/api";
import { ConnectionTests } from "./ConnectionTests";
import { setPath, type ConfigObject } from "./configuration";

vi.mock("../../lib/api", () => ({ webRequest: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(webRequest).mockResolvedValue("Fixture connection accepted");
});

const cases = [
  [
    "search",
    "torrent-search",
    "Torrent client",
    "testTorrent",
    {
      torrent_method: "clients.torrents.method",
      host: "clients.torrents.host",
      username: "clients.torrents.username",
      password: "clients.torrents.password",
    },
  ],
  [
    "search",
    "nzb-search",
    "SABnzbd",
    "testSABnzbd",
    {
      host: "clients.nzb.sabnzbd.host",
      username: "clients.nzb.sabnzbd.username",
      password: "clients.nzb.sabnzbd.password",
      apikey: "clients.nzb.sabnzbd.apiKey",
    },
  ],
  [
    "search",
    "nzb-search",
    "NZBGet",
    "testNZBget",
    {
      host: "clients.nzb.nzbget.host",
      username: "clients.nzb.nzbget.username",
      password: "clients.nzb.nzbget.password",
      use_https: "clients.nzb.nzbget.useHttps",
    },
  ],
  [
    "notifications",
    "home-theater-nas",
    "Kodi",
    "testKODI",
    {
      host: "notifiers.kodi.host",
      username: "notifiers.kodi.username",
      password: "notifiers.kodi.password",
    },
  ],
  [
    "notifications",
    "home-theater-nas",
    "Plex server",
    "testPMS",
    {
      host: "notifiers.plex.server.host",
      username: "notifiers.plex.server.username",
      password: "notifiers.plex.server.password",
      plex_server_token: "notifiers.plex.server.token",
    },
  ],
  [
    "notifications",
    "home-theater-nas",
    "Plex client",
    "testPHT",
    {
      host: "notifiers.plex.client.host",
      username: "notifiers.plex.client.username",
      password: "notifiers.plex.client.password",
    },
  ],
  [
    "notifications",
    "home-theater-nas",
    "Emby",
    "testEMBY",
    { host: "notifiers.emby.host", emby_apikey: "notifiers.emby.apiKey" },
  ],
  [
    "notifications",
    "home-theater-nas",
    "NMJ",
    "testNMJ",
    {
      host: "notifiers.nmj.host",
      database: "notifiers.nmj.database",
      mount: "notifiers.nmj.mount",
    },
  ],
  ["notifications", "home-theater-nas", "NMJv2", "testNMJv2", { host: "notifiers.nmjv2.host" }],
  ["notifications", "social", "Twitter", "testTwitter", {}],
  [
    "notifications",
    "social",
    "Trakt",
    "testTrakt",
    { blacklist_name: "notifiers.trakt.blacklistName" },
  ],
  ["notifications", "social", "Slack", "testslack", { slack_webhook: "notifiers.slack.webhook" }],
  [
    "notifications",
    "social",
    "Email",
    "testEmail",
    {
      host: "notifiers.email.host",
      port: "notifiers.email.port",
      smtp_from: "notifiers.email.from",
      use_tls: "notifiers.email.tls",
      user: "notifiers.email.username",
      pwd: "notifiers.email.password",
      to: "notifiers.email.addressList",
    },
  ],
  [
    "notifications",
    "devices",
    "Discord",
    "testDiscord",
    {
      discord_webhook: "notifiers.discord.webhook",
      discord_tts: "notifiers.discord.tts",
      discord_override_avatar: "notifiers.discord.overrideAvatar",
    },
  ],
  [
    "notifications",
    "devices",
    "Telegram",
    "testTelegram",
    { telegram_id: "notifiers.telegram.id", telegram_apikey: "notifiers.telegram.api" },
  ],
  [
    "notifications",
    "devices",
    "Growl",
    "testGrowl",
    { host: "notifiers.growl.host", password: "notifiers.growl.password" },
  ],
  [
    "notifications",
    "devices",
    "Prowl",
    "testProwl",
    { prowl_api: "notifiers.prowl.api", prowl_priority: "notifiers.prowl.priority" },
  ],
  [
    "notifications",
    "devices",
    "Boxcar",
    "testBoxcar2",
    { accesstoken: "notifiers.boxcar2.accessToken" },
  ],
  [
    "notifications",
    "devices",
    "Pushover",
    "testPushover",
    { userKey: "notifiers.pushover.userKey", apiKey: "notifiers.pushover.apiKey" },
  ],
  ["notifications", "devices", "Pushbullet", "testPushbullet", { api: "notifiers.pushbullet.api" }],
  [
    "notifications",
    "devices",
    "Pushalot",
    "testPushalot",
    { authorizationToken: "notifiers.pushalot.authToken" },
  ],
  [
    "notifications",
    "devices",
    "Join",
    "testJoin",
    { api: "notifiers.join.api", device: "notifiers.join.device" },
  ],
  [
    "notifications",
    "devices",
    "Free Mobile",
    "testFreeMobile",
    { freemobile_id: "notifiers.freemobile.id", freemobile_apikey: "notifiers.freemobile.api" },
  ],
  ["notifications", "devices", "Desktop notification", "testLibnotify", {}],
] satisfies [string, string, string, string, Record<string, string>][];

it.each(cases)(
  "%s/%s: %s sends the backend parameter contract through a mocked transport",
  async (section, tab, label, action, paths) => {
    const config: ConfigObject = {};
    const expected: Record<string, string> = {};
    for (const [parameter, path] of Object.entries(paths)) {
      const value = ["use_tls", "use_https", "discord_tts", "discord_override_avatar"].includes(
        parameter,
      )
        ? true
        : path.endsWith(".host") || parameter === "to" || parameter === "prowl_api"
          ? [`fixture-${parameter}-one`, `fixture-${parameter}-two`]
          : `fixture ${parameter} & +`;
      setPath(config, path, value);
      expected[parameter] =
        parameter === "use_tls" ? "1" : Array.isArray(value) ? value.join(",") : String(value);
    }
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}
      >
        <ConnectionTests section={section} tab={tab} config={config} />
      </QueryClientProvider>,
    );
    expect(webRequest).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: label, exact: true }));
    await waitFor(() => expect(webRequest).toHaveBeenCalledOnce());
    const url = new URL(String(vi.mocked(webRequest).mock.calls[0]?.[0]), "http://fixture/");
    expect(url.pathname).toBe(`/home/${action}`);
    expect(Object.fromEntries(url.searchParams)).toEqual(expected);
    expect(await screen.findByText(`${label}: Fixture connection accepted`)).toBeInTheDocument();
  },
);

it("keeps email TLS disabled when saved preferences disable it and shows transport errors", async () => {
  vi.mocked(webRequest).mockRejectedValue(new Error("Fixture denied connection"));
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}
    >
      <ConnectionTests
        section="notifications"
        tab="social"
        config={{ notifiers: { email: { tls: false } } }}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Email", exact: true }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Fixture denied connection");
  const url = new URL(String(vi.mocked(webRequest).mock.calls[0]?.[0]), "http://fixture/");
  expect(url.searchParams.get("use_tls")).toBe("0");
});
