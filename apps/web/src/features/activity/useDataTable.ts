import { useState } from "react";
import {
  columnFilteringFeature,
  globalFilteringFeature,
  rowPaginationFeature,
  rowSelectionFeature,
  rowSortingFeature,
  createFilteredRowModel,
  createPaginatedRowModel,
  createSortedRowModel,
  filterFn_includesString,
  sortFn_alphanumeric,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import type { ColumnDef, RowSelectionState, SortingState } from "@tanstack/react-table";
import type { Row } from "./data";
export const dataTableFeatures = tableFeatures({
  columnFilteringFeature,
  globalFilteringFeature,
  rowPaginationFeature,
  rowSelectionFeature,
  rowSortingFeature,
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  paginatedRowModel: createPaginatedRowModel(),
  filterFns: { includesString: filterFn_includesString },
  sortFns: { alphanumeric: sortFn_alphanumeric },
});
export type DataColumn = ColumnDef<typeof dataTableFeatures, Row>;
export function useDataTable(
  data: Row[],
  columns: DataColumn[],
  selected: RowSelectionState | undefined,
  onSelectionChange: ((value: RowSelectionState) => void) | undefined,
  rowId: ((row: Row, index: number) => string) | undefined,
) {
  const [sorting, setSorting] = useState<SortingState>([]);
  const [search, setSearch] = useState("");
  const table = useTable({
    features: dataTableFeatures,
    data,
    columns,
    getRowId: rowId,
    defaultColumn: { sortFn: "alphanumeric" },
    globalFilterFn: "includesString",
    state: { sorting, globalFilter: search, rowSelection: selected ?? {} },
    onSortingChange: setSorting,
    onGlobalFilterChange: setSearch,
    onRowSelectionChange: (updater) =>
      onSelectionChange?.(typeof updater === "function" ? updater(selected ?? {}) : updater),
    initialState: { pagination: { pageIndex: 0, pageSize: 25 } },
  });
  return { table, search, setSearch };
}
