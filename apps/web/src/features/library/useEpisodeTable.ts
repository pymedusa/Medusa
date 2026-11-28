import { useMemo, useState } from "react";
import { useTable } from "@tanstack/react-table";
import type { RowSelectionState, SortingState, Updater } from "@tanstack/react-table";
import type { Episode } from "./library-data";
import { createEpisodeColumns, type EpisodeColumnOptions } from "./episode-columns";
import {
  episodeTableFeatures,
  readEpisodePreference,
  saveEpisodePreference,
} from "./episode-table-features";
export function useEpisodeTable(
  data: Episode[],
  options: EpisodeColumnOptions,
  selection: RowSelectionState,
  setSelection: (updater: Updater<RowSelectionState>) => void,
  paginate: boolean,
) {
  const { slug, anime, scene, subtitles, qualities, qualityKeys, dateFormat } = options;
  const columns = useMemo(
    () =>
      createEpisodeColumns({ slug, anime, scene, subtitles, qualities, qualityKeys, dateFormat }),
    [slug, anime, scene, subtitles, qualities, qualityKeys, dateFormat],
  );
  const [search, setSearch] = useState("");
  const [sorting, setSorting] = useState<SortingState>(() => {
    const fields = readEpisodePreference("sort-field");
    const directions = readEpisodePreference("sort-type");
    return [
      { id: "season", desc: true },
      {
        id: Array.isArray(fields) ? String(fields[0] ?? "episode") : "episode",
        desc: !Array.isArray(directions) || directions[0] !== "asc",
      },
    ];
  });
  const [columnVisibility, setColumnVisibility] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(
      columns.map((column) => [
        String(column.id),
        column.id !== "season" &&
          (readEpisodePreference(String(column.header)) === null
            ? column.id !== "quality"
            : readEpisodePreference(String(column.header)) !== true),
      ]),
    ),
  );
  const initialPageSize = readEpisodePreference("pagination-perPage");
  const table = useTable({
    features: episodeTableFeatures,
    data,
    columns,
    getRowId: (episode) => episode.slug,
    defaultColumn: { sortFn: "alphanumeric", filterFn: "includesString" },
    globalFilterFn: "includesString",
    state: { rowSelection: selection, globalFilter: search, sorting, columnVisibility },
    onRowSelectionChange: setSelection,
    onGlobalFilterChange: setSearch,
    onSortingChange: (updater) => {
      const next = (typeof updater === "function" ? updater(sorting) : updater).filter(
        (item) => item.id !== "season",
      );
      setSorting([{ id: "season", desc: true }, ...next]);
      saveEpisodePreference(
        "sort-field",
        next.map((item) => item.id),
      );
      saveEpisodePreference(
        "sort-type",
        next.map((item) => (item.desc ? "desc" : "asc")),
      );
    },
    onColumnVisibilityChange: (updater) => {
      const next = typeof updater === "function" ? updater(columnVisibility) : updater;
      setColumnVisibility(next);
      for (const column of columns)
        if (typeof column.header === "string" && column.id !== "season")
          saveEpisodePreference(column.header, next[String(column.id)] === false);
    },
    initialState: {
      pagination: {
        pageIndex: 0,
        pageSize:
          typeof initialPageSize === "number" && [25, 50, 100, 250, 500].includes(initialPageSize)
            ? initialPageSize
            : 50,
      },
    },
    manualPagination: !paginate,
  });
  return { table, search, setSearch };
}
