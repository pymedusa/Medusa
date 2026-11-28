import { z } from "zod";
import type { LibraryShow } from "./library-data";
export const showEditSchema = z
  .object({
    location: z.string().min(1, "Enter a show folder"),
    language: z.string().min(2),
    defaultEpisodeStatus: z.string(),
    paused: z.boolean(),
    anime: z.boolean(),
    sports: z.boolean(),
    airByDate: z.boolean(),
    scene: z.boolean(),
    dvdOrder: z.boolean(),
    seasonFolders: z.boolean(),
    subtitlesEnabled: z.boolean(),
    templates: z.boolean(),
    showLists: z.array(z.string()),
    requiredWords: z.string(),
    ignoredWords: z.string(),
    requiredWordsExclude: z.boolean(),
    ignoredWordsExclude: z.boolean(),
    blacklist: z.string(),
    whitelist: z.string(),
    airdateOffset: z
      .string()
      .refine(
        (value) =>
          value.trim() !== "" && Number.isInteger(Number(value)) && Math.abs(Number(value)) <= 672,
        "Enter a whole number of hours from -672 to 672",
      ),
    allowed: z.array(z.number()),
    preferred: z.array(z.number()),
  })
  .refine(
    (value) => [value.anime, value.sports, value.airByDate].filter(Boolean).length <= 1,
    "Select only one episode format",
  );
export type ShowEditDraft = z.infer<typeof showEditSchema>;
export interface ShowEditSettings {
  main?: { showDefaults?: { showLists?: string[] } };
  anime?: { autoAnimeToList?: boolean; showlistDefaultAnime?: string[] };
  indexers?: { main?: { validLanguages?: string[] } };
  layout?: { show?: { showListOrder?: string[] } };
  search?: { filters?: { ignored?: string[]; required?: string[] } };
}
export interface ShowEditFieldsProps {
  draft: ShowEditDraft;
  onChange: (patch: Partial<ShowEditDraft>) => void;
  settings?: ShowEditSettings;
}
export const words = (value: string) =>
  value
    .split(",")
    .map((word) => word.trim())
    .filter(Boolean);
export function showEditDefaults(show: LibraryShow): ShowEditDraft {
  const config = show.config;
  return {
    location: config.location ?? "",
    language: show.language ?? "en",
    defaultEpisodeStatus: config.defaultEpisodeStatus ?? "Skipped",
    paused: !!config.paused,
    anime: !!config.anime,
    sports: !!config.sports,
    airByDate: !!config.airByDate,
    scene: !!config.scene,
    dvdOrder: !!config.dvdOrder,
    seasonFolders: !!config.seasonFolders,
    subtitlesEnabled: !!config.subtitlesEnabled,
    templates: !!config.templates,
    showLists: Array.isArray(config.showLists) ? config.showLists.map(String) : [],
    requiredWords: config.release?.requiredWords?.join(", ") ?? "",
    ignoredWords: config.release?.ignoredWords?.join(", ") ?? "",
    requiredWordsExclude: !!config.release?.requiredWordsExclude,
    ignoredWordsExclude: !!config.release?.ignoredWordsExclude,
    blacklist: config.release?.blacklist?.join(", ") ?? "",
    whitelist: config.release?.whitelist?.join(", ") ?? "",
    airdateOffset: String(config.airdateOffset ?? 0),
    allowed: config.qualities?.allowed ?? [],
    preferred: config.qualities?.preferred ?? [],
  };
}
