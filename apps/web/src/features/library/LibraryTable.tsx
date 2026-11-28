import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { flexRender } from "@tanstack/react-table";
import { useLibraryTable, type LibraryColumn } from "./use-library-table";
import { LibraryCell } from "./LibraryCell";
import { LibraryColumns } from "./LibraryColumns";
import { LibraryTableRows } from "./LibraryTableRows";
import { api } from "../../lib/api";
import type { Show } from "../../lib/types";
import { type ShowStats } from "./library-data";

const columns = [
  "Next Ep",
  "Prev Ep",
  "Show",
  "Network",
  "Indexer",
  "Quality",
  "Downloads",
  "Size",
  "Active",
  "Status",
  "Xem",
];
// Reserve both date columns even when the currently mounted rows have no air date.
const columnSizes: Record<string, number> = {
  "Next Ep": 144,
  "Prev Ep": 144,
  Network: 78,
  Indexer: 72,
  Quality: 72,
  Downloads: 96,
  Size: 52,
  Active: 64,
  Status: 68,
  Xem: 54,
};
export function LibraryTable({
  shows,
  layout = "simple",
  stats,
}: {
  shows: Show[];
  layout?: string;
  stats: Record<string, ShowStats>;
}) {
  const qualities = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities: { values: { value: number; name: string }[] } }>("config/consts"),
  });
  const definitions = useMemo<LibraryColumn[]>(() => {
    const qualityText = (show: Show) => {
      const quality = show.config?.qualities as { allowed?: number[] } | undefined;
      return (quality?.allowed ?? [])
        .map(
          (value) =>
            qualities.data?.qualities?.values.find((item) => item.value === value)?.name ?? value,
        )
        .join(", ");
    };
    function value(show: Show, column: string): string | number {
      switch (column) {
        case "Next Ep":
          return String(show.nextAirDate ?? "");
        case "Prev Ep":
          return String(show.prevAirDate ?? "");
        case "Show":
          return show.title;
        case "Network":
          return show.network ?? "";
        case "Indexer":
          return String(show.indexer ?? show.id.slug.replace(/\d+$/, ""));
        case "Quality":
          return qualityText(show);
        case "Downloads":
          return (stats[show.id.slug]?.epDownloaded ?? 0) / (stats[show.id.slug]?.epTotal || 1);
        case "Size":
          return stats[show.id.slug]?.seriesSize ?? 0;
        case "Active":
          return !show.config?.paused && show.status === "Continuing" ? "yes" : "no";
        case "Status":
          return show.status ?? "";
        default:
          return Array.isArray(show.xemNumbering) && show.xemNumbering.length ? "yes" : "no";
      }
    }
    return columns.map((column) => ({
      id: column,
      header: column,
      size:
        column === "Show"
          ? layout === "banner"
            ? 362
            : layout === "small"
              ? 220
              : 200
          : columnSizes[column],
      accessorFn: (show) => value(show, column),
      sortFn: column === "Downloads" || column === "Size" ? "basic" : "alphanumeric",
      enableColumnFilter: [
        "Show",
        "Network",
        "Indexer",
        "Quality",
        "Active",
        "Status",
        "Xem",
      ].includes(column),
      cell: LibraryCell,
    }));
  }, [stats, qualities.data, layout]);
  const table = useLibraryTable(layout, shows, definitions, stats);
  const visibleColumns = table.getVisibleLeafColumns();
  return (
    <div className={`table-scroll legacy-library-table layout-${layout}`}>
      <LibraryColumns
        columns={columns}
        hidden={columns.filter((id) => !table.getColumn(id)?.getIsVisible())}
        onToggle={(id) => table.getColumn(id)?.toggleVisibility()}
      />
      <table
        data-library-show-count={table.getRowModel().rows.length}
        aria-rowcount={table.getRowModel().rows.length + 2}
        style={{
          minWidth: table.getTotalSize(),
          width: layout === "banner" ? table.getTotalSize() : undefined,
        }}
      >
        <colgroup>
          {visibleColumns.map((column) => (
            <col key={column.id} data-column={column.id} style={{ width: column.getSize() }} />
          ))}
        </colgroup>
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
                >
                  <button
                    type="button"
                    className="plain-button"
                    onClick={header.column.getToggleSortingHandler()}
                  >
                    {flexRender(header.column.columnDef.header, header.getContext())}
                  </button>
                </th>
              ))}
            </tr>
          ))}
          <tr>
            {visibleColumns.map((column) => (
              <th key={column.id}>
                {column.getCanFilter() && (
                  <input
                    aria-label={`Filter ${column.id}`}
                    value={String(column.getFilterValue() ?? "")}
                    onChange={(event) => column.setFilterValue(event.target.value)}
                  />
                )}
              </th>
            ))}
          </tr>
        </thead>
        <LibraryTableRows
          rows={table.getRowModel().rows}
          layout={layout}
          columns={visibleColumns.length}
        />
      </table>
    </div>
  );
}
