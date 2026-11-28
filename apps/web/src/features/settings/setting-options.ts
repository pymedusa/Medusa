import { formatClock } from "../../lib/display-time";
import {
  choices,
  displayName,
  getPath,
  mergeSections,
  object,
  type ConfigObject,
  type FieldSpec,
} from "./configuration";

export interface SettingOption {
  value: string;
  label: string;
}
export type SettingOptionContext = Record<string, string | boolean | undefined>;
const pairs = (values: readonly (readonly [string | number, string])[]): SettingOption[] =>
  values.map(([value, label]) => ({ value: String(value), label }));
const strings = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
const processMethods = pairs([
  ["copy", "Copy"],
  ["move", "Move"],
  ["hardlink", "Hard Link"],
  ["symlink", "Symbolic Link"],
  ["keeplink", "Keep Link"],
]);
const staticOptions: Record<string, SettingOption[]> = {
  defaultPage: pairs([
    ["home", "Shows"],
    ["schedule", "Schedule"],
    ["history", "History"],
    ["news", "News"],
    ["IRC", "IRC"],
  ]),
  "logs.privacyLevel": pairs([
    ["high", "HIGH"],
    ["normal", "NORMAL"],
    ["low", "LOW"],
  ]),
  "search.general.checkPropersInterval": pairs([
    ["daily", "24 hours"],
    ["4h", "4 hours"],
    ["90m", "90 mins"],
    ["45m", "45 mins"],
    ["30m", "30 mins"],
    ["15m", "15 mins"],
  ]),
  "clients.nzb.nzbget.priority": pairs([
    [-100, "Very low"],
    [-50, "Low"],
    [0, "Normal"],
    [50, "High"],
    [100, "Very high"],
    [900, "Force"],
  ]),
  "clients.torrents.authType": pairs([
    ["none", "None"],
    ["basic", "Basic"],
    ["digest", "Digest"],
  ]),
  "clients.torrents.method": pairs([
    ["blackhole", "Black hole"],
    ["rss", "RSS Feed"],
    ["utorrent", "uTorrent"],
    ["transmission", "Transmission"],
    ["deluge", "Deluge (via WebUI)"],
    ["deluged", "Deluge (via Daemon)"],
    ["downloadstation", "Synology DS"],
    ["rtorrent", "rTorrent"],
    ["qbittorrent", "qBittorrent"],
    ["mlnet", "MLDonkey"],
  ]),
  "clients.nzb.method": pairs([
    ["blackhole", "Black hole"],
    ["rss", "RSS Feed"],
    ["nzbget", "NZBget"],
    ["sabnzbd", "SABnzbd"],
  ]),
  "postProcessing.processMethod": processMethods,
  "postProcessing.processMethodTorrent": processMethods,
  "postProcessing.processMethodNzb": processMethods,
  "postProcessing.naming.animeNamingType": pairs([
    [1, "Add Absolute Number"],
    [2, "Only Absolute Number"],
    [3, "No Absolute Number"],
  ]),
  "postProcessing.fileTimestampTimezone": pairs([
    ["local", "Local"],
    ["network", "Network"],
  ]),
  "layout.timezoneDisplay": pairs([
    ["local", "Local"],
    ["network", "Network"],
  ]),
  "layout.home": pairs([
    ["poster", "Poster"],
    ["small", "Small Poster"],
    ["banner", "Banner"],
    ["simple", "Simple"],
  ]),
  "notifiers.trakt.methodAdd": pairs([
    [0, "Skip all"],
    [1, "Download pilot only"],
    [2, "Get whole show"],
  ]),
  "notifiers.prowl.priority": pairs([
    [-2, "Very Low"],
    [-1, "Moderate"],
    [0, "Normal"],
    [1, "High"],
    [2, "Emergency"],
  ]),
  "notifiers.pushover.priority": pairs([
    [-2, "Lowest"],
    [-1, "Low"],
    [0, "Normal"],
    [1, "High"],
    [2, "Emergency"],
  ]),
  "notifiers.pushover.sound": pairs([
    ["default", "Default"],
    ["pushover", "Pushover"],
    ["bike", "Bike"],
    ["bugle", "Bugle"],
    ["cashregister", "Cash Register"],
    ["classical", "classical"],
    ["cosmic", "Cosmic"],
    ["falling", "Falling"],
    ["gamelan", "Gamelan"],
    ["incoming", "Incoming"],
    ["intermission", "Intermission"],
    ["magic", "Magic"],
    ["mechanical", "Mechanical"],
    ["pianobar", "Piano Bar"],
    ["siren", "Siren"],
    ["spacealarm", "Space Alarm"],
    ["tugboat", "Tug Boat"],
    ["alien", "Alien Alarm (long)"],
    ["climb", "Climb (long)"],
    ["persistant", "Persistent (long)"],
    ["echo", "Pushover Echo (long)"],
    ["updown", "Up Down (long)"],
    ["none", "None (silent)"],
  ]),
};
const dynamicPaths = new Set([
  "indexerDefault",
  "indexerDefaultLanguage",
  "layout.dateStyle",
  "layout.timeStyle",
  "cpuPreset",
  "epDefaultDeletedStatus",
  "notifiers.trakt.defaultIndexer",
  "postProcessing.downloadHandler.torrentSeedAction",
  "postProcessing.naming.multiEp",
  "postProcessing.naming.animeMultiEp",
]);
const languages = new Intl.DisplayNames(["en"], { type: "language" });
export function settingOptionDependency(path: string): string | undefined {
  if (path === "epDefaultDeletedStatus") return "skipRemovedFiles";
  if (path === "postProcessing.downloadHandler.torrentSeedAction") return "clients.torrents.method";
  return undefined;
}
export function hasDynamicSettingOptions(path: string) {
  return dynamicPaths.has(path);
}
export function staticSettingOptions(spec: FieldSpec): SettingOption[] | undefined {
  return (
    staticOptions[spec.path] ??
    choices[spec.path] ??
    spec.options?.map((value) => ({
      value,
      label: spec.optionLabels?.[value] ?? displayName(value),
    }))
  );
}
export function settingOptions(
  spec: FieldSpec,
  configuration: ConfigObject = {},
  context: SettingOptionContext = {},
  sample = new Date(),
): SettingOption[] | undefined {
  const indexers = object(configuration.indexers);
  const indexerMain = object(indexers.main);
  const main = object(configuration.main);
  const configuredIndexers = Object.entries(object(indexers.indexers)).map(([key, value]) => ({
    key,
    id: object(value).id,
    name: object(value).name,
  }));
  const current = (path: string) => context[path] ?? getPath(mergeSections(configuration), path);
  switch (spec.path) {
    case "indexerDefault":
      return [
        { value: "0", label: "All Indexers" },
        ...configuredIndexers
          .filter((item) => typeof item.id === "number" && typeof item.name === "string")
          .map((item) => ({ value: String(item.id), label: String(item.name) })),
      ];
    case "notifiers.trakt.defaultIndexer": {
      const available = object(indexerMain.traktIndexers);
      return configuredIndexers
        .filter((item) => available[item.key] && typeof item.id === "number")
        .map((item) => ({ value: String(item.id), label: item.key }));
    }
    case "indexerDefaultLanguage":
      return strings(indexerMain.validLanguages).map((value) => {
        let label = value;
        try {
          label = languages.of(value) ?? value;
        } catch {
          /* Preserve unrecognized backend language codes. */
        }
        return { value, label };
      });
    case "layout.dateStyle":
    case "layout.timeStyle": {
      const date = spec.path === "layout.dateStyle";
      const presets = strings(main[date ? "datePresets" : "timePresets"]);
      return [
        { value: "%x", label: "Use System Default" },
        ...[...new Set(presets)]
          .filter((value) => value !== "%x")
          .map((value) => ({
            value,
            label: formatClock(sample, date ? value : "", date ? "" : value),
          })),
      ];
    }
    case "postProcessing.naming.multiEp":
    case "postProcessing.naming.animeMultiEp":
      return Object.entries(
        object(getPath(configuration, "postprocessing.multiEpStrings")),
      ).flatMap(([value, label]) => (typeof label === "string" ? [{ value, label }] : []));
    case "cpuPreset": {
      const presets = Object.keys(object(getPath(configuration, "system.cpuPresets")));
      return presets.length ? presets.map((value) => ({ value, label: value })) : choices.cpuPreset;
    }
    case "epDefaultDeletedStatus": {
      const skipped =
        current("skipRemovedFiles") === true || current("skipRemovedFiles") === "true";
      const keys = skipped ? ["skipped", "ignored"] : ["skipped", "ignored", "archived"];
      const raw = getPath(configuration, "consts.statuses");
      const statuses = Array.isArray(raw) ? raw.map(object) : [];
      return keys.flatMap((key) => {
        const status = statuses.find((item) => item.key === key);
        return status && typeof status.value === "number" && typeof status.name === "string"
          ? [{ value: String(status.value), label: status.name }]
          : [];
      });
    }
    case "postProcessing.downloadHandler.torrentSeedAction":
      return pairs([
        ["", "No action"],
        ["remove", "Remove torrent"],
        ["pause", "Pause torrent"],
        ...(current("clients.torrents.method") === "rtorrent"
          ? []
          : ([["remove_with_data", "Remove torrent with data"]] as [string, string][])),
      ]);
    default:
      return staticSettingOptions(spec);
  }
}
