import { useMemo, useState } from "react";
import { DisplayDate } from "../../components/DisplayDate";
import {
  columnFilteringFeature,
  rowSortingFeature,
  createFilteredRowModel,
  createSortedRowModel,
  filterFn_includesString,
  sortFn_basic,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import type { ColumnDef, ColumnFiltersState, SortingState } from "@tanstack/react-table";
import { SearchDownloadCell } from "./SearchDownloadCell";
import type { SearchResult } from "./search-data";

const searchResultsFeatures = tableFeatures({
  columnFilteringFeature,
  rowSortingFeature,
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  filterFns: { includesString: filterFn_includesString },
  sortFns: { basic: sortFn_basic },
});
export const searchResultRowId = (result: SearchResult) =>
  JSON.stringify([result.provider.id, result.identifier]);

export function useSearchResultsTable(
  results: SearchResult[],
  pending: boolean,
  snatched: string[],
  onDownload: (result: SearchResult) => void,
) {
  const [sorting, setSorting] = useState<SortingState>([{ id: "seeders", desc: true }]);
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const columns = useMemo<ColumnDef<typeof searchResultsFeatures, SearchResult>[]>(
    () => [
      {
        id: "release",
        accessorKey: "release",
        header: "Release",
        filterFn: "includesString",
        sortFn: (a, b) => a.original.release.localeCompare(b.original.release),
        cell: ({ row }) => row.original.release,
      },
      {
        id: "provider",
        accessorFn: (result) => result.provider.name,
        header: "Provider",
        enableSorting: false,
        cell: ({ row }) => row.original.provider.name,
      },
      {
        id: "size",
        accessorKey: "size",
        header: "Size",
        sortFn: "basic",
        cell: ({ row }) =>
          row.original.size > 0 ? `${(row.original.size / 1024 ** 3).toFixed(2)} GB` : "Unknown",
      },
      {
        id: "seeders",
        accessorKey: "seeders",
        header: "Seeders",
        sortFn: "basic",
        cell: ({ row }) => (row.original.seeders < 0 ? "Unknown" : row.original.seeders),
      },
      {
        id: "pubdate",
        accessorKey: "pubdate",
        header: "Published",
        enableSorting: false,
        cell: ({ row }) => <DisplayDate value={row.original.pubdate} empty="Unknown" />,
      },
      {
        id: "download",
        header: "Download",
        enableSorting: false,
        cell: ({ row }) => (
          <SearchDownloadCell
            result={row.original}
            pending={pending}
            sent={snatched.includes(row.id)}
            onDownload={onDownload}
          />
        ),
      },
    ],
    [pending, snatched, onDownload],
  );
  return useTable({
    features: searchResultsFeatures,
    data: results,
    columns,
    getRowId: searchResultRowId,
    state: { sorting, columnFilters },
    onSortingChange: setSorting,
    onColumnFiltersChange: setColumnFilters,
  });
}
