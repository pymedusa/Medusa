import { useState } from "react";
import {
  columnFilteringFeature,
  columnVisibilityFeature,
  columnSizingFeature,
  rowSortingFeature,
  createFilteredRowModel,
  createSortedRowModel,
  filterFn_includesString,
  sortFn_alphanumeric,
  sortFn_basic,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import type {
  ColumnDef,
  ColumnFiltersState,
  SortingState,
  ColumnVisibilityState,
} from "@tanstack/react-table";
import type { Show } from "../../lib/types";
import type { ShowStats } from "./library-data";
export interface LibraryTableMeta {
  layout: string;
  stats: Record<string, ShowStats>;
}
export const libraryTableFeatures = tableFeatures({
  columnFilteringFeature,
  columnVisibilityFeature,
  columnSizingFeature,
  rowSortingFeature,
  tableMeta: {} as LibraryTableMeta,
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  filterFns: { includesString: filterFn_includesString },
  sortFns: { alphanumeric: sortFn_alphanumeric, basic: sortFn_basic },
});
export type LibraryColumn = ColumnDef<typeof libraryTableFeatures, Show>;
const fields: Record<string, string> = {
  Show: "title",
  "Next Ep": "nextAirDate",
  "Prev Ep": "prevAirDate",
  Network: "network",
  Indexer: "indexer",
  Quality: "config.qualities",
  Downloads: "stats.tooltip.percentage",
  Size: "stats.episodes.size",
  Status: "status",
};
function readCookie(key: string): unknown {
  const encoded = encodeURIComponent(key);
  const value = document.cookie
    .split("; ")
    .find((cookie) => cookie.startsWith(`${encoded}=`))
    ?.slice(encoded.length + 1);
  if (!value) return null;
  try {
    return JSON.parse(decodeURIComponent(value));
  } catch {
    return null;
  }
}
function saveCookie(key: string, value: unknown) {
  document.cookie = `${encodeURIComponent(key)}=${encodeURIComponent(JSON.stringify(value))}; path=/; max-age=31536000; SameSite=Lax`;
}
export function useLibraryTable(
  layout: string,
  data: Show[],
  columns: LibraryColumn[],
  stats: Record<string, ShowStats>,
) {
  const prefix = `home-${layout === "small" ? "small-poster" : layout}`;
  const [columnVisibility, setColumnVisibility] = useState<ColumnVisibilityState>(() =>
    Object.fromEntries(
      columns.map((column) => [column.id!, readCookie(`${prefix}-${column.id}`) !== true]),
    ),
  );
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const [sorting, setSorting] = useState<SortingState>(() => {
    const saved = readCookie(`${prefix}-sort-field`);
    const order = readCookie(`${prefix}-sort-type`);
    return [
      {
        id:
          Object.entries(fields).find(
            ([, field]) => field === (Array.isArray(saved) ? saved[0] : "title"),
          )?.[0] ?? "Show",
        desc: Array.isArray(order) && order[0] === "desc",
      },
    ];
  });
  return useTable({
    features: libraryTableFeatures,
    data,
    columns,
    meta: { layout, stats },
    getRowId: (show) => show.id.slug,
    defaultColumn: { sortFn: "alphanumeric", filterFn: "includesString" },
    enableSortingRemoval: false,
    state: { sorting, columnFilters, columnVisibility },
    onColumnFiltersChange: setColumnFilters,
    onColumnVisibilityChange: (update) => {
      const next = typeof update === "function" ? update(columnVisibility) : update;
      setColumnVisibility(next);
      for (const column of columns)
        saveCookie(`${prefix}-${column.id}`, next[column.id!] === false);
    },
    onSortingChange: (update) => {
      const next = typeof update === "function" ? update(sorting) : update;
      setSorting(next);
      const first = next[0];
      if (first) {
        saveCookie(`${prefix}-sort-field`, [fields[first.id] ?? first.id]);
        saveCookie(`${prefix}-sort-type`, [first.desc ? "desc" : "asc"]);
      }
    },
  });
}
