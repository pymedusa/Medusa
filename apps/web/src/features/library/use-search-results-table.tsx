import { useEffect, useMemo, useState } from "react";
import { DisplayDate } from "../../components/DisplayDate";
import {
  columnFilteringFeature,
  columnVisibilityFeature,
  rowPaginationFeature,
  createPaginatedRowModel,
  rowSortingFeature,
  createFilteredRowModel,
  createSortedRowModel,
  filterFn_includesString,
  sortFn_basic,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import type {
  ColumnDef,
  ColumnFiltersState,
  ColumnVisibilityState,
  SortingState,
} from "@tanstack/react-table";
import { SearchDownloadCell } from "./SearchDownloadCell";
import type { SearchResult } from "./search-data";
import type { LibraryShow } from "./library-data";
import { ShowQuality } from "./ShowQuality";
import { SearchReleaseGroup } from "./SearchReleaseGroup";
import { releaseWarnings, type ReleaseRules } from "./search-release-rules";
import { readSearchPreference, writeSearchPreference } from "./search-result-preferences";
export const searchColumns: Record<string, string> = {
  release: "Release",
  releaseGroup: "Group",
  provider: "Provider",
  quality: "Quality",
  seeders: "Seeds",
  leechers: "Peers",
  size: "Size",
  dateAdded: "Added",
  pubdate: "Published",
  time: "Updated",
};

const searchResultsFeatures = tableFeatures({
  columnFilteringFeature,
  columnVisibilityFeature,
  rowPaginationFeature,
  paginatedRowModel: createPaginatedRowModel(),
  rowSortingFeature,
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  filterFns: { includesString: filterFn_includesString },
  sortFns: { basic: sortFn_basic },
});
export const searchResultRowId = (result: SearchResult) =>
  JSON.stringify([result.provider.id, result.identifier]);

const emptyRules: ReleaseRules = {};

export function useSearchResultsTable(
  results: SearchResult[],
  pending: boolean,
  snatched: string[],
  onDownload: (result: SearchResult) => void,
  show?: LibraryShow,
  rules: ReleaseRules = emptyRules,
) {
  const [sorting, setSorting] = useState<SortingState>(() => [
    {
      id: readSearchPreference<string[]>("sort-field", ["quality"])[0] ?? "quality",
      desc: readSearchPreference<string[]>("sort-type", ["desc"])[0] === "desc",
    },
  ]);
  const [columnVisibility, setColumnVisibility] = useState<ColumnVisibilityState>(() =>
    Object.fromEntries(
      Object.entries(searchColumns).map(([id, label]) => [id, !readSearchPreference(label, false)]),
    ),
  );
  const [pagination, setPagination] = useState(() => ({
    pageIndex: 0,
    pageSize: readSearchPreference("pagination-perPage", 50),
  }));
  useEffect(() => {
    writeSearchPreference(
      "sort-field",
      sorting.map((sort) => sort.id),
    );
    writeSearchPreference(
      "sort-type",
      sorting.map((sort) => (sort.desc ? "desc" : "asc")),
    );
  }, [sorting]);
  useEffect(() => {
    for (const [id, visible] of Object.entries(columnVisibility))
      writeSearchPreference(searchColumns[id]!, !visible);
  }, [columnVisibility]);
  useEffect(() => {
    writeSearchPreference("pagination-perPage", pagination.pageSize);
  }, [pagination.pageSize]);
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const columns = useMemo<ColumnDef<typeof searchResultsFeatures, SearchResult>[]>(
    () => [
      {
        id: "release",
        accessorKey: "release",
        header: "Release",
        filterFn: "includesString",
        sortFn: (a, b) => a.original.release.localeCompare(b.original.release),
        cell: ({ row }) => {
          const warnings = releaseWarnings(row.original.release, show, rules);
          return (
            <span title={warnings.join("; ")}>
              {row.original.release}
              {warnings.length > 0 && (
                <span className="release-warning" aria-label={warnings.join("; ")}>
                  {" "}
                  ⚠
                </span>
              )}
            </span>
          );
        },
      },
      {
        id: "releaseGroup",
        accessorKey: "releaseGroup",
        header: "Group",
        filterFn: "includesString",
        sortFn: (a, b) =>
          (a.original.releaseGroup ?? "").localeCompare(b.original.releaseGroup ?? ""),
        cell: ({ row }) => <SearchReleaseGroup group={row.original.releaseGroup} show={show} />,
      },
      {
        id: "quality",
        accessorKey: "quality",
        header: "Quality",
        sortFn: "basic",
        filterFn: (row, id, value) => row.getValue(id) === Number(value),
        cell: ({ row }) => <ShowQuality values={[row.original.quality]} />,
      },
      {
        id: "provider",
        accessorFn: (result) => result.provider.name,
        header: "Provider",
        filterFn: "includesString",
        sortFn: (a, b) => a.original.provider.name.localeCompare(b.original.provider.name),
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
        header: "Seeds",
        sortFn: "basic",
        cell: ({ row }) => (row.original.seeders < 0 ? "Unknown" : row.original.seeders),
      },
      {
        id: "leechers",
        accessorKey: "leechers",
        header: "Peers",
        sortFn: "basic",
        cell: ({ row }) =>
          row.original.leechers === undefined || row.original.leechers < 0
            ? "Unknown"
            : row.original.leechers,
      },
      ...(["dateAdded", "time"] as const).map((id) => ({
        id,
        accessorKey: id,
        header: searchColumns[id],
        sortFn: "basic" as const,
        cell: ({ row }: { row: { original: SearchResult } }) => (
          <DisplayDate value={row.original[id]} empty="Unknown" seconds />
        ),
      })),
      {
        id: "pubdate",
        accessorKey: "pubdate",
        header: "Published",
        sortFn: "basic",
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
    [pending, snatched, onDownload, show, rules],
  );
  return useTable({
    features: searchResultsFeatures,
    data: results,
    columns,
    getRowId: searchResultRowId,
    state: { sorting, columnFilters, columnVisibility, pagination },
    onColumnVisibilityChange: setColumnVisibility,
    onPaginationChange: setPagination,
    onSortingChange: setSorting,
    onColumnFiltersChange: (updater) => {
      setColumnFilters(updater);
      setPagination((value) => ({ ...value, pageIndex: 0 }));
    },
  });
}
