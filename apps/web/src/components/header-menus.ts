export type HeaderAction = "plex" | "kodi" | "emby" | "checkUpdates" | "logout";
export type HeaderLink = {
  href: string;
  label: string;
  icon: string;
  native?: boolean;
  target?: "_blank";
  badge?: number;
  tone?: "danger" | "warning";
  action?: HeaderAction;
};
export type HeaderEntry = HeaderLink | { separator: string };
export interface HeaderConfiguration {
  main?: {
    recentShows?: { name: string; showSlug: string }[];
    logs?: { numErrors?: number; numWarnings?: number; loggingLevels?: { warning?: number } };
    webInterface?: { username?: string };
  };
  system?: { news?: { unread?: number } };
  notifiers?: {
    plex?: { server?: { enabled?: boolean; host?: string | string[] } };
    kodi?: { enabled?: boolean; host?: string | string[] };
    emby?: { enabled?: boolean; host?: string | string[] };
  };
  clients?: { torrents?: { enabled?: boolean; method?: string } };
  search?: { general?: { failedDownloads?: { enabled?: boolean } } };
  subtitles?: { enabled?: boolean };
}
const link = (href: string, label: string, icon: string): HeaderLink => ({ href, label, icon });
export const configMenu = [
  link("/config/", "Help & Info", "help"),
  link("/config/general/", "General", "config"),
  link("/config/backuprestore/", "Backup & Restore", "backup"),
  link("/config/search/", "Search Settings", "manage-searches"),
  link("/config/providers/", "Search Providers", "provider"),
  link("/config/subtitles/", "Subtitles Settings", "backlog"),
  link("/config/postProcessing/", "Post-Processing", "postprocess"),
  link("/config/notifications/", "Notifications", "notification"),
  link("/config/anime/", "Anime", "anime"),
];
export function showsMenu(configuration: HeaderConfiguration, activeSlug: string): HeaderEntry[] {
  const recent = (configuration.main?.recentShows ?? []).filter(
    (show) => show.showSlug !== activeSlug,
  );
  return [
    link("/home/", "Show List", "home"),
    link("/addShows/", "Add Shows", "addshow"),
    link("/addRecommended/", "Add Recommended Shows", "addshow"),
    link("/home/postprocess/", "Manual Post-Processing", "postprocess"),
    ...(recent.length
      ? [
          { separator: "recent-shows" },
          ...recent.map((show) =>
            link(
              `/home/displayShow?showslug=${encodeURIComponent(show.showSlug)}`,
              show.name,
              "addshow",
            ),
          ),
        ]
      : []),
  ];
}
export function manageMenu(configuration: HeaderConfiguration): HeaderEntry[] {
  const { notifiers, clients, search, subtitles } = configuration;
  const result: HeaderEntry[] = [
    link("/manage/", "Mass Update", "manage"),
    link("/manage/changeIndexer/", "Change Indexer", "manage-change"),
    link("/manage/backlogOverview/", "Backlog Overview", "backlog-view"),
    link("/manage/manageSearches/", "Manage Searches", "manage-searches"),
    link("/manage/episodeStatuses/", "Episode Status Management", "manage2"),
  ];
  const media = [
    { name: "plex" as const, title: "PLEX", config: notifiers?.plex?.server },
    { name: "kodi" as const, title: "KODI", config: notifiers?.kodi },
    { name: "emby" as const, title: "Emby", config: notifiers?.emby },
  ];
  for (const item of media)
    if (item.config?.enabled && item.config.host?.length)
      result.push({
        ...link(`/home/update${item.name.toUpperCase()}/`, `Update ${item.title}`, item.name),
        action: item.name,
        native: true,
      });
  if (clients?.torrents?.enabled && clients.torrents.method !== "blackhole")
    result.push({
      ...link("/manage/manageTorrents/", "Manage Torrents", "bittorrent"),
      native: true,
      target: "_blank",
    });
  if (search?.general?.failedDownloads?.enabled)
    result.push(link("/manage/failedDownloads/", "Failed Downloads", "failed-download"));
  if (subtitles?.enabled)
    result.push(link("/manage/subtitleMissed/", "Missed Subtitle Management", "backlog"));
  return result;
}
export function toolsMenu(configuration: HeaderConfiguration): HeaderEntry[] {
  const logs = configuration.main?.logs;
  const result: HeaderEntry[] = [
    { ...link("/news/", "News", "news"), badge: configuration.system?.news?.unread },
    link("/IRC/", "IRC", "irc"),
    link("/changes/", "Changelog", "changelog"),
    { separator: "logs" },
  ];
  if (logs?.numErrors)
    result.push({
      ...link("/errorlogs/", "View Errors", "error"),
      badge: logs.numErrors,
      tone: "danger",
    });
  if (logs?.numWarnings)
    result.push({
      ...link(
        `/errorlogs/?level=${logs.loggingLevels?.warning ?? 30}`,
        "View Warnings",
        "viewlog-errors",
      ),
      badge: logs.numWarnings,
      tone: "warning",
    });
  result.push(
    link("/errorlogs/viewlog/", "View Log", "viewlog"),
    { separator: "operations" },
    { ...link("/home/update", "Check For Updates", "update"), action: "checkUpdates" },
    link("/home/restart", "Restart", "restart"),
    link("/home/shutdown", "Shutdown", "shutdown"),
  );
  if (configuration.main?.webInterface?.username)
    result.push({ ...link("/logout", "Logout", "shutdown"), native: true, action: "logout" });
  result.push({ separator: "status" }, link("/home/status/", "Server Status", "info"));
  return result;
}
export function headerBadge(configuration: HeaderConfiguration) {
  const errors = configuration.main?.logs?.numErrors ?? 0;
  const warnings = configuration.main?.logs?.numWarnings ?? 0;
  return {
    count: errors + warnings + (configuration.system?.news?.unread ?? 0),
    tone: errors ? "danger" : warnings ? "warning" : "",
  };
}
