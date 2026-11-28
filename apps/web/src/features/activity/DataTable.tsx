import { TableSelectionHeader } from "./TableSelectionHeader";
import { TableSelectionCell } from "./TableSelectionCell";
import { useMemo } from "react";
import type { ReactNode } from "react";
import { flexRender } from "@tanstack/react-table";
import type { RowSelectionState } from "@tanstack/react-table";
import { useDataTable } from "./useDataTable";
import type { DataColumn, RemoteTable } from "./useDataTable";
import { field, text } from "./data";
import type { Row } from "./data";

type Field = { key: string; label: string; render?: (row: Row) => ReactNode; sortable?: boolean };
type Props = {
  data: Row[];
  remote?: RemoteTable;
  pagination?: boolean;
  filter?: boolean;
  fields: Field[];
  caption: string;
  selected?: RowSelectionState;
  onSelectionChange?: (value: RowSelectionState) => void;
  rowId?: (row: Row, index: number) => string;
};
export function DataTable({
  data,
  fields,
  caption,
  selected,
  onSelectionChange,
  rowId,
  remote,
  pagination = true,
  filter = true,
}: Props) {
  const columns = useMemo<DataColumn[]>(() => {
    const result: DataColumn[] = fields.map((item) => ({
      id: item.key,
      enableSorting: item.sortable !== false,
      header: item.label,
      accessorFn: (row) => text(field(row, item.key)),
      cell: ({ row }) =>
        item.render ? item.render(row.original) : text(field(row.original, item.key)),
    }));
    if (onSelectionChange)
      result.unshift({
        id: "selection",
        enableSorting: false,
        header: TableSelectionHeader,
        cell: TableSelectionCell,
      });
    return result;
  }, [fields, onSelectionChange]);
  const { table, search, setSearch } = useDataTable(
    data,
    columns,
    selected,
    onSelectionChange,
    rowId,
    remote,
    pagination,
  );
  return (
    <div className="panel">
      {!remote && filter && (
        <label className="field">
          Filter {caption.toLowerCase()}
          <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
        </label>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-left">
          <caption className="sr-only">{caption}</caption>
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => (
                  <th
                    key={header.id}
                    scope="col"
                    aria-sort={
                      header.column.getIsSorted() === "asc"
                        ? "ascending"
                        : header.column.getIsSorted() === "desc"
                          ? "descending"
                          : "none"
                    }
                    className="px-3 py-3"
                  >
                    {header.column.getCanSort() ? (
                      <button
                        type="button"
                        className="button secondary"
                        onClick={header.column.getToggleSortingHandler()}
                      >
                        {flexRender(header.column.columnDef.header, header.getContext())}
                        {header.column.getIsSorted() === "asc"
                          ? " ↑"
                          : header.column.getIsSorted() === "desc"
                            ? " ↓"
                            : ""}
                      </button>
                    ) : (
                      flexRender(header.column.columnDef.header, header.getContext())
                    )}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id}>
                {row.getAllCells().map((cell) => (
                  <td key={cell.id} className="border-t px-3 py-3 align-top">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.length === 0 && <p className="muted py-6">No {caption.toLowerCase()} to display.</p>}
      {pagination && (
        <div className="toolbar">
          <button
            type="button"
            className="button secondary"
            disabled={!table.getCanPreviousPage()}
            onClick={() => table.previousPage()}
          >
            Previous
          </button>
          <span>
            Page {table.state.pagination.pageIndex + 1} of {Math.max(1, table.getPageCount())}
          </span>
          <button
            type="button"
            className="button secondary"
            disabled={!table.getCanNextPage()}
            onClick={() => table.nextPage()}
          >
            Next
          </button>
          <span className="muted">
            {remote?.total ?? table.getFilteredRowModel().rows.length} records
          </span>
        </div>
      )}
    </div>
  );
}
