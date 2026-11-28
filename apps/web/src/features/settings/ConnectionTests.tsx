import { useMutation } from "@tanstack/react-query";
import { webRequest } from "../../lib/api";
import { getPath, type ConfigObject } from "./configuration";

type Connection = { label: string; action: string; values: Record<string, string> };
const clients: Connection[] = [
  {
    label: "Torrent client",
    action: "testTorrent",
    values: {
      torrent_method: "clients.torrents.method",
      host: "clients.torrents.host",
      username: "clients.torrents.username",
      password: "clients.torrents.password",
    },
  },
  {
    label: "SABnzbd",
    action: "testSABnzbd",
    values: {
      host: "clients.nzb.sabnzbd.host",
      username: "clients.nzb.sabnzbd.username",
      password: "clients.nzb.sabnzbd.password",
      apikey: "clients.nzb.sabnzbd.apiKey",
    },
  },
  {
    label: "NZBGet",
    action: "testNZBget",
    values: {
      host: "clients.nzb.nzbget.host",
      username: "clients.nzb.nzbget.username",
      password: "clients.nzb.nzbget.password",
      use_https: "clients.nzb.nzbget.useHttps",
    },
  },
];
const notifications: Connection[] = [
  {
    label: "Discord",
    action: "testDiscord",
    values: {
      discord_webhook: "notifiers.discord.webhook",
      discord_tts: "notifiers.discord.tts",
      discord_override_avatar: "notifiers.discord.overrideAvatar",
    },
  },
  {
    label: "Telegram",
    action: "testTelegram",
    values: { telegram_id: "notifiers.telegram.id", telegram_apikey: "notifiers.telegram.api" },
  },
  { label: "Slack", action: "testslack", values: { slack_webhook: "notifiers.slack.webhook" } },
  {
    label: "Email",
    action: "testEmail",
    values: {
      host: "notifiers.email.host",
      port: "notifiers.email.port",
      smtp_from: "notifiers.email.from",
      use_tls: "notifiers.email.tls",
      user: "notifiers.email.username",
      pwd: "notifiers.email.password",
      to: "notifiers.email.addressList",
    },
  },
  {
    label: "Kodi",
    action: "testKODI",
    values: {
      host: "notifiers.kodi.host",
      username: "notifiers.kodi.username",
      password: "notifiers.kodi.password",
    },
  },
  {
    label: "Plex server",
    action: "testPMS",
    values: {
      host: "notifiers.plex.server.host",
      username: "notifiers.plex.server.username",
      password: "notifiers.plex.server.password",
      plex_server_token: "notifiers.plex.server.token",
    },
  },
  {
    label: "Plex client",
    action: "testPHT",
    values: {
      host: "notifiers.plex.client.host",
      username: "notifiers.plex.client.username",
      password: "notifiers.plex.client.password",
    },
  },
  {
    label: "Emby",
    action: "testEMBY",
    values: { host: "notifiers.emby.host", emby_apikey: "notifiers.emby.apiKey" },
  },
  {
    label: "Growl",
    action: "testGrowl",
    values: { host: "notifiers.growl.host", password: "notifiers.growl.password" },
  },
  {
    label: "Prowl",
    action: "testProwl",
    values: { prowl_api: "notifiers.prowl.api", prowl_priority: "notifiers.prowl.priority" },
  },
  {
    label: "Boxcar",
    action: "testBoxcar2",
    values: { accesstoken: "notifiers.boxcar2.accessToken" },
  },
  {
    label: "Pushover",
    action: "testPushover",
    values: { userKey: "notifiers.pushover.userKey", apiKey: "notifiers.pushover.apiKey" },
  },
  { label: "Pushbullet", action: "testPushbullet", values: { api: "notifiers.pushbullet.api" } },
  {
    label: "Pushalot",
    action: "testPushalot",
    values: { authorizationToken: "notifiers.pushalot.authToken" },
  },
  {
    label: "Join",
    action: "testJoin",
    values: { api: "notifiers.join.api", device: "notifiers.join.device" },
  },
  {
    label: "Free Mobile",
    action: "testFreeMobile",
    values: {
      freemobile_id: "notifiers.freemobile.id",
      freemobile_apikey: "notifiers.freemobile.api",
    },
  },
  {
    label: "Trakt",
    action: "testTrakt",
    values: { blacklist_name: "notifiers.trakt.blacklistName" },
  },
  {
    label: "NMJ",
    action: "testNMJ",
    values: {
      host: "notifiers.nmj.host",
      database: "notifiers.nmj.database",
      mount: "notifiers.nmj.mount",
    },
  },
  { label: "NMJv2", action: "testNMJv2", values: { host: "notifiers.nmjv2.host" } },
  { label: "Twitter", action: "testTwitter", values: {} },
  { label: "Desktop notification", action: "testLibnotify", values: {} },
];
export function ConnectionTests({
  section,
  tab,
  config,
}: {
  section: string;
  tab?: string;
  config: ConfigObject;
}) {
  const homeActions = new Set([
    "testKODI",
    "testPMS",
    "testPHT",
    "testEMBY",
    "testNMJ",
    "testNMJv2",
  ]);
  const socialActions = new Set(["testEmail", "testTrakt", "testslack", "testTwitter"]);
  const actions = (section === "search" ? clients : notifications).filter((action) => {
    if (!tab) return true;
    if (tab === "nzb-search") return action.action !== "testTorrent";
    if (tab === "torrent-search") return action.action === "testTorrent";
    if (tab === "home-theater-nas") return homeActions.has(action.action);
    if (tab === "social") return socialActions.has(action.action);
    return !homeActions.has(action.action) && !socialActions.has(action.action);
  });
  const test = useMutation({
    mutationFn: async (action: Connection) => {
      const params = new URLSearchParams();
      for (const [key, path] of Object.entries(action.values)) {
        const value = getPath(config, path);
        // The email notifier uses the legacy numeric TLS flag; other handlers
        // accept checkbox strings through checkbox_to_value.
        params.set(
          key,
          action.action === "testEmail" && key === "use_tls"
            ? value
              ? "1"
              : "0"
            : Array.isArray(value)
              ? value.join(",")
              : String(value ?? ""),
        );
      }
      const result = await webRequest<unknown>(`home/${action.action}?${params.toString()}`);
      return `${action.label}: ${typeof result === "string" ? result.replace(/<[^>]*>/g, "") : String(result)}`;
    },
  });
  return (
    <section className="panel">
      <h2>Test connections</h2>
      <p>Tests use your saved settings. Notification tests send a test message.</p>
      <div className="toolbar">
        {actions.map((action) => (
          <button
            key={action.action}
            type="button"
            className="button secondary"
            disabled={test.isPending}
            onClick={() => test.mutate(action)}
          >
            {action.label}
          </button>
        ))}
      </div>
      {test.isPending && <output>Testing connection…</output>}
      {test.isError && (
        <p className="error" role="alert">
          {test.error.message}
        </p>
      )}
      {test.isSuccess && <output>{test.data}</output>}
    </section>
  );
}
