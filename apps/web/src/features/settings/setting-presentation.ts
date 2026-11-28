import type { FieldSpec } from "./configuration";
import type { SettingReader } from "./setting-visibility";
const torrentTitles: Record<string, string> = {
  utorrent: "uTorrent",
  transmission: "Transmission",
  deluge: "Deluge",
  deluged: "Deluge",
  downloadstation: "Synology DS",
  rtorrent: "rTorrent",
  qbittorrent: "qBittorrent",
  mlnet: "MLDonkey",
};
const torrentExamples: Record<string, string> = {
  utorrent: "http://localhost:8000",
  transmission: "http://localhost:9091",
  deluge: "http://localhost:8112",
  deluged: "scgi://localhost:58846",
  downloadstation: "http://localhost:5000",
  rtorrent: "scgi://localhost:5000 or https://localhost/rutorrent/plugins/httprpc/action.php",
  qbittorrent: "http://localhost:8080",
  mlnet: "http://localhost:4080",
};
export function presentSetting(spec: FieldSpec, read: SettingReader): FieldSpec {
  const method = String(read("clients.torrents.method") ?? "");
  const title = torrentTitles[method] ?? "Torrent client";
  switch (spec.path) {
    case "clients.torrents.host":
      return {
        ...spec,
        label: `${title} host:port`,
        hint: `URL to your ${title} client${torrentExamples[method] ? ` (e.g. ${torrentExamples[method]})` : ""}.`,
      };
    case "clients.torrents.username":
      return { ...spec, label: `${title} username` };
    case "clients.torrents.password":
      return { ...spec, label: `${title} password` };
    case "clients.torrents.seedTime":
      return {
        ...spec,
        label:
          method === "transmission" ? "Stop seeding when inactive for" : "Minimum seeding time is",
      };
    default:
      return spec;
  }
}
