import type { FieldSpec } from "./configuration";
export type SettingReader = (path: string) => unknown;
const dependsOn: Record<string, string> = {
  "layout.fanartBackgroundOpacity": "layout.fanartBackground",
  "webInterface.httpsCert": "webInterface.httpsEnable",
  "webInterface.httpsKey": "webInterface.httpsEnable",
  "logs.dbDebug": "developer",
  "git.reset": "developer",
  "git.resetBranches": "developer",
  "anime.showlistDefaultAnime": "anime.autoAnimeToList",
  "search.general.checkPropersInterval": "search.general.downloadPropers",
  "search.general.propersSearchDays": "search.general.downloadPropers",
  "search.general.failedDownloads.deleteFailed": "search.general.failedDownloads.enabled",
  "search.general.maxCacheAge": "search.general.cacheTrimming",
  "postProcessing.autoPostprocessorFrequency": "postProcessing.processAutomatically",
  "postProcessing.downloadHandler.frequency": "postProcessing.downloadHandler.enabled",
  "postProcessing.downloadHandler.torrentSeedRatio": "postProcessing.downloadHandler.enabled",
  "postProcessing.processMethodTorrent": "postProcessing.specificProcessMethod",
  "postProcessing.processMethodNzb": "postProcessing.specificProcessMethod",
  "postProcessing.naming.patternAnime": "postProcessing.naming.enableCustomNamingAnime",
  "postProcessing.naming.animeMultiEp": "postProcessing.naming.enableCustomNamingAnime",
  "postProcessing.naming.animeNamingType": "postProcessing.naming.enableCustomNamingAnime",
  "postProcessing.naming.patternSports": "postProcessing.naming.enableCustomNamingSports",
  "postProcessing.naming.patternAirByDate": "postProcessing.naming.enableCustomNamingAirByDate",
  "search.delay.duration": "search.delay.enabled",
};
const torrentCapabilities: Record<string, string[]> = {
  rpcUrl: ["transmission"],
  highBandwidth: ["transmission"],
  verifySSL: ["deluge", "deluged", "rtorrent", "qbittorrent", "mlnet"],
  label: ["utorrent", "deluge", "deluged", "rtorrent", "qbittorrent"],
  labelAnime: ["utorrent", "deluge", "deluged", "rtorrent", "qbittorrent"],
  path: ["transmission", "deluge", "deluged", "downloadstation", "rtorrent", "qbittorrent"],
  seedLocation: ["transmission", "deluge", "deluged"],
  seedTime: ["transmission", "utorrent"],
  paused: ["utorrent", "transmission", "deluge", "deluged", "qbittorrent"],
};
function torrentVisible(path: string, read: SettingReader): boolean {
  if (path === "clients.torrents.enabled") return true;
  if (!read("clients.torrents.enabled")) return false;
  const method = String(read("clients.torrents.method") ?? "");
  const name = path.slice("clients.torrents.".length);
  if (name === "method") return true;
  if (["dir", "saveMagnetFile"].includes(name)) return method === "blackhole";
  if (["", "blackhole", "rss"].includes(method)) return false;
  const scgi = method === "rtorrent" && String(read("clients.torrents.host")).startsWith("scgi://");
  if (name === "authType") return method === "rtorrent" && !scgi;
  if (name === "username") return method !== "deluge" && !scgi;
  if (name === "password") return !scgi;
  const supported = torrentCapabilities[name];
  return supported ? supported.includes(method) : true;
}
export function isSettingVisible(spec: FieldSpec, read: SettingReader): boolean {
  const path = spec.path;
  const dependency = dependsOn[path];
  if (dependency && !read(dependency)) return false;
  if (path.startsWith("clients.torrents.")) return torrentVisible(path, read);
  if (path.startsWith("clients.nzb.") && path !== "clients.nzb.enabled") {
    if (!read("clients.nzb.enabled")) return false;
    const method = read("clients.nzb.method");
    if (path === "clients.nzb.dir") return method === "blackhole";
    if (path.startsWith("clients.nzb.sabnzbd.")) return method === "sabnzbd";
    if (path.startsWith("clients.nzb.nzbget.")) return method === "nzbget";
  }
  if (path.startsWith("clients.rss.")) {
    const client = spec.tab === "torrent-search" ? "torrents" : "nzb";
    return Boolean(read(`clients.${client}.enabled`)) && read(`clients.${client}.method`) === "rss";
  }
  if (path.startsWith("notifiers.")) {
    const prefix = path
      .split(".")
      .slice(0, path.startsWith("notifiers.plex.") ? 3 : 2)
      .join(".");
    if (path !== `${prefix}.enabled` && !read(`${prefix}.enabled`)) return false;
    if (path === "notifiers.trakt.removeWatchlist")
      return Boolean(read("notifiers.trakt.sync") || read("notifiers.trakt.syncWatchlist"));
    if (
      [
        "methodAdd",
        "syncToWatchlist",
        "removeSerieslist",
        "removeShowFromApplication",
        "startPaused",
      ].some((key) => path === `notifiers.trakt.${key}`)
    )
      return Boolean(read("notifiers.trakt.syncWatchlist"));
  }
  if (
    path.startsWith("subtitles.") &&
    spec.tab === "subtitles_search" &&
    path !== "subtitles.enabled"
  )
    return Boolean(read("subtitles.enabled"));
  if (path.startsWith("anime.anidb.") && path !== "anime.anidb.enabled")
    return Boolean(read("anime.anidb.enabled"));
  if (path.startsWith("recommended.") && path !== "recommended.cache.shows") {
    if (!read("recommended.cache.shows")) return false;
    if (path === "recommended.trakt.selectedLists") return Boolean(read("recommended.cache.trakt"));
  }
  if (["proxyProviders", "proxyIndexers", "proxyClients", "proxyOthers"].includes(path))
    return Boolean(read("proxySetting"));
  return true;
}
