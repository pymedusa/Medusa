import { getPath, object, type ConfigObject } from "./configuration";
import type { SettingOption } from "./setting-options";
const sources: Record<string, string> = {
  "subtitles.languages": "subtitles.codeFilter",
  "recommended.trakt.selectedLists": "main.recommended.trakt.availableLists",
  "anime.showlistDefaultAnime": "layout.show.showListOrder",
};
export function hasSettingListOptions(path: string): boolean {
  return path in sources;
}
export function settingListOptions(path: string, configuration: ConfigObject): SettingOption[] {
  const values = getPath(configuration, sources[path] ?? "");
  if (!Array.isArray(values)) return [];
  return values.flatMap((value) => {
    if (typeof value === "string") return [{ value, label: value }];
    const row = object(value);
    return typeof row.id === "string" && typeof row.name === "string"
      ? [{ value: row.id, label: row.name }]
      : [];
  });
}
