import {
  columnFilteringFeature,
  globalFilteringFeature,
  rowPaginationFeature,
  rowSelectionFeature,
  rowSortingFeature,
  columnVisibilityFeature,
  createFilteredRowModel,
  createPaginatedRowModel,
  createSortedRowModel,
  filterFn_includesString,
  sortFn_alphanumeric,
  sortFn_basic,
  tableFeatures,
} from "@tanstack/react-table";
import type { ColumnDef, ReactTable, Row } from "@tanstack/react-table";
import type { Episode } from "./library-data";
export const episodeTableFeatures = tableFeatures({
  columnFilteringFeature,
  globalFilteringFeature,
  rowPaginationFeature,
  rowSelectionFeature,
  rowSortingFeature,
  columnVisibilityFeature,
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  paginatedRowModel: createPaginatedRowModel(),
  filterFns: { includesString: filterFn_includesString },
  sortFns: { alphanumeric: sortFn_alphanumeric, basic: sortFn_basic },
});
export type EpisodeColumn = ColumnDef<typeof episodeTableFeatures, Episode>;
export type EpisodeTableInstance = ReactTable<typeof episodeTableFeatures, Episode>;
export type EpisodeTableRow = Row<typeof episodeTableFeatures, Episode>;
export type QualityProfile = { allowed: number[]; preferred: number[] };
export function overviewStatus(episode: Episode, qualities?: QualityProfile): string {
  const status = episode.status;
  if (["Unset", "Unaired"].includes(status)) return "Unaired";
  if (["Skipped", "Ignored"].includes(status)) return "Skipped";
  if (status === "Archived") return "Preferred";
  if (["Wanted", "Failed"].includes(status)) return "Wanted";
  if (status.startsWith("Snatched")) return "Snatched";
  if (status === "Downloaded" && qualities) {
    if (qualities.preferred.includes(episode.quality ?? 0)) return "Preferred";
    if (qualities.allowed.includes(episode.quality ?? 0))
      return qualities.preferred.length ? "Allowed" : "Preferred";
    return "Wanted";
  }
  return status;
}
export function episodeFileSize(bytes: number): string {
  if (!bytes) return "0 B";
  const unit = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), 4);
  return `${(bytes / 1024 ** unit).toFixed(unit ? 2 : 0)} ${["B", "KiB", "MiB", "GiB", "TiB"][unit]}`;
}
export function readEpisodePreference(key: string): unknown {
  const name = encodeURIComponent(`displayShow-${key}`);
  const cookie = document.cookie.split("; ").find((value) => value.startsWith(name + "="));
  try {
    return cookie ? JSON.parse(decodeURIComponent(cookie.slice(name.length + 1))) : null;
  } catch {
    return null;
  }
}
export function saveEpisodePreference(key: string, value: unknown) {
  document.cookie = `${encodeURIComponent(`displayShow-${key}`)}=${encodeURIComponent(JSON.stringify(value))}; path=/; max-age=31536000; SameSite=Lax`;
}
