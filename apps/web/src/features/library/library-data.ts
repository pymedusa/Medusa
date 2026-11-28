import { api } from "../../lib/api";

export interface Episode {
  slug: string;
  season: number;
  episode: number;
  title: string;
  description?: string;
  airDate?: string;
  status: string;
  quality?: number;
  watched?: boolean;
  subtitles?: string[];
  content?: { hasNfo?: boolean; hasTbn?: boolean };
  absoluteNumber?: number;
  scene?: { season?: number; episode?: number; absoluteNumber?: number };
  file?: { location?: string; name?: string; properPath?: string; size?: number };
}
export interface SearchTemplate {
  id: number | null;
  title: string;
  template: string;
  season: number;
  enabled: boolean;
  default: boolean;
  seasonSearch: boolean;
}
export interface LibraryShow {
  id: { slug: string; [key: string]: string | number | null };
  title: string;
  indexer: string;
  network?: string;
  status?: string;
  plot?: string;
  language?: string;
  genres?: string[];
  airs?: string;
  airsFormatValid?: boolean;
  size?: number;
  runtime?: number;
  year?: { start?: number };
  rating?: { imdb?: { rating: number | string; votes: number | string } };
  externals?: Record<string, string | number>;
  imdbInfo?: { imdbId?: string };
  xemNumbering?: unknown[];
  config: {
    paused?: boolean;
    location?: string;
    anime?: boolean;
    scene?: boolean;
    sports?: boolean;
    airByDate?: boolean;
    dvdOrder?: boolean;
    seasonFolders?: boolean;
    subtitlesEnabled?: boolean;
    defaultEpisodeStatus?: string;
    aliases?: { season: number; title: string }[];
    airdateOffset?: number;
    templates?: boolean;
    searchTemplates?: SearchTemplate[];
    qualities?: { allowed: number[]; preferred: number[] };
    release?: {
      requiredWords?: string[];
      ignoredWords?: string[];
      requiredWordsExclude?: boolean;
      ignoredWordsExclude?: boolean;
      blacklist?: string[];
      whitelist?: string[];
    };
    [key: string]: unknown;
  };
}
export interface IndexerResult {
  language?: string;
  indexer: string;
  indexerId: number;
  id: number;
  title: string;
  date: string;
  network: string;
  added: boolean;
}
export interface ExistingDirectory {
  path: string;
  alreadyAdded: boolean;
  metadata: { seriesId: number | null; seriesName: string | null; indexer: number | null };
}
export const indexerNames: Record<number, string> = { 1: "tvdb", 3: "tvmaze", 4: "tmdb" };
export const json = (method: string, body: unknown): RequestInit => ({
  method,
  body: JSON.stringify(body),
});
export const showPath = (slug: string, page = "displayShow", params: Record<string, string> = {}) =>
  `/home/${page}?${new URLSearchParams({ showslug: slug, ...params })}`;
export const errorText = (error: unknown) =>
  error instanceof Error ? error.message : String(error);
export async function getEpisodes(slug: string): Promise<Episode[]> {
  const episodes: Episode[] = [];
  for (let page = 1; ; page += 1) {
    const rows = await api<Episode[]>(
      `series/${slug}/episodes?detailed=true&limit=1000&page=${page}`,
    );
    episodes.push(...rows);
    if (rows.length < 1000) return episodes;
  }
}
export function numberList(value: string): number[] {
  return value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean)
    .map(Number);
}

export interface ShowStats {
  indexerId: number;
  seriesId: number;
  epDownloaded: number;
  epTotal: number;
  epSnatched: number;
  seriesSize?: number;
}
