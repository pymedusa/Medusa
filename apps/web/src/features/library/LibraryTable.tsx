import { useQuery } from "@tanstack/react-query";
import { useContext, useMemo } from "react";
import { flexRender } from "@tanstack/react-table";
import { useLibraryTable, type LibraryColumn } from "./use-library-table";
import { LibraryCell } from "./LibraryCell";
import { LibraryColumns } from "./LibraryColumns";
import { LibraryTableRows } from "./LibraryTableRows";
import { api } from "../../lib/api";
import type { Show } from "../../lib/types";
import { type ShowStats } from "./library-data";
import { displayDate } from "../../lib/display-time";
import { useDatePreferences } from "../../lib/use-date-preferences";
import { useTableTextWidth } from "./use-table-text-width";
import { LibrarySizingContext } from "./library-sizing-context";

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
  "Next Ep": 80,
  "Prev Ep": 80,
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
  const preferences = useDatePreferences();
  const sortArticle = (preferences as { sortArticle?: boolean }).sortArticle ?? false;
  const textWidth = useTableTextWidth();
  const sizingShows = useContext(LibrarySizingContext) ?? shows;
  const qualities = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities: { values: { value: number; name: string }[] } }>("config/consts"),
  });
  const tableShows = useMemo(
    () =>
      shows.map((show) => ({
        ...show,
        sortTitle: sortArticle ? show.title : show.title.replace(/^(?:the|a|an)\s+/i, ""),
        qualitySummary: (
          (show.config?.qualities as { allowed?: number[] } | undefined)?.allowed ?? []
        )
          .map(
            (value) =>
              qualities.data?.qualities?.values.find((item) => item.value === value)?.name ?? value,
          )
          .join(", "),
      })),
    [shows, qualities.data, sortArticle],
  );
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
          return String(show.sortTitle ?? show.title);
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
    const sizes = Object.fromEntries(
      columns.map((column) => [
        column,
        Math.max(columnSizes[column] ?? 200, textWidth(column, true) + 24),
      ]),
    );
    for (const show of sizingShows) {
      for (const column of ["Next Ep", "Prev Ep", "Quality", "Size", "Status"]) {
        const raw = value(show, column);
        const text = column.endsWith("Ep")
          ? displayDate(raw, preferences)
          : column === "Size"
            ? `${(Number(raw) / 1024 ** 3).toFixed(1)} GB`
            : String(raw);
        sizes[column] = Math.max(sizes[column]!, textWidth(text) + 16);
      }
      sizes.Downloads = Math.max(
        sizes.Downloads!,
        textWidth(
          `${stats[show.id.slug]?.epDownloaded ?? 0} / ${stats[show.id.slug]?.epTotal ?? 0}`,
        ) + 16,
      );
      // Up to five indexers, XEM, and fanart.tv. Keep their actual icon strip on one line.
      const ids = { ...(show.externals as Record<string, unknown>), ...show.id };
      const count =
        ["tvdb", "tvmaze", "tmdb", "imdb", "trakt"].filter(
          (key) =>
            ids[key] ||
            (key === "imdb" && (show.imdbInfo as { imdbId?: string } | undefined)?.imdbId) ||
            show.id.slug.startsWith(key),
        ).length +
        (ids.tvdb ? 1 : 0) +
        (Array.isArray(show.xemNumbering) && show.xemNumbering.length ? 1 : 0);
      sizes.Indexer = Math.max(sizes.Indexer!, count * 19 + 13);
      sizes.Show = Math.max(
        sizes.Show!,
        Math.min(500, textWidth(show.title) + (layout === "small" ? 70 : 0) + 16),
      );
    }
    return columns.map((column) => ({
      id: column,
      header: column,
      size: column === "Show" ? (layout === "banner" ? 362 : sizes.Show) : sizes[column],
      accessorFn: (show) =>
        column === "Quality"
          ? String(show.qualitySummary ?? qualityText(show))
          : value(show, column),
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
  }, [stats, qualities.data, layout, sizingShows, preferences, textWidth]);
  const table = useLibraryTable(layout, tableShows, definitions, stats);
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
          width: table.getTotalSize(),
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
