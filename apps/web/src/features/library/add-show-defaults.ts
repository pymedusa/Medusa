export interface AddShowSettings {
  rootDirs?: (string | number)[];
  indexerDefault?: number;
  indexerDefaultLanguage?: string;
  showDefaults?: {
    status?: number;
    statusAfter?: number;
    quality?: number;
    anime?: boolean;
    scene?: boolean;
    seasonFolders?: boolean;
    subtitles?: boolean;
    showLists?: string[];
  };
}
const statuses: Record<number, string> = { 3: "wanted", 5: "skipped", 6: "archived", 7: "ignored" };
export const statusValues: Record<string, number> = {
  wanted: 3,
  skipped: 5,
  archived: 6,
  ignored: 7,
};
function qualities(mask: number) {
  return Array.from({ length: 16 }, (_, bit) => 2 ** bit).filter((value) => (mask & value) !== 0);
}
export function addShowDefaults(settings: AddShowSettings = {}, directory = "", language?: string) {
  const defaults = settings.showDefaults;
  const roots = settings.rootDirs ?? [];
  const quality = defaults?.quality ?? 0;
  return {
    folder: directory || String(roots[Number(roots[0] ?? -1) + 1] ?? ""),
    language: language ?? settings.indexerDefaultLanguage ?? "en",
    status: statuses[defaults?.status ?? 5] ?? "skipped",
    statusAfter: statuses[defaults?.statusAfter ?? 5] ?? "skipped",
    anime: defaults?.anime ?? false,
    scene: defaults?.scene ?? false,
    seasonFolders: defaults?.seasonFolders ?? true,
    subtitles: defaults?.subtitles ?? false,
    showLists: (defaults?.showLists ?? []).join("\n"),
    allowed: qualities(quality % 65536),
    preferred: qualities(Math.floor(quality / 65536)),
  };
}
