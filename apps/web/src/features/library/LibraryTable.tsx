import { useQuery } from "@tanstack/react-query";
import { useLibraryTable } from "./use-library-table";
import { LibraryColumns } from "./LibraryColumns";
import { ShowNetwork } from "./ShowNetwork";
import { ShowExternalLinks } from "./ShowExternalLinks";
import { AppLink } from "../../components/AppLink";
import { api, webRoot } from "../../lib/api";
import type { Show } from "../../lib/types";
import { ShowPoster } from "./ShowPoster";
import { showPath, type ShowStats } from "./library-data";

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
export function LibraryTable({
  shows,
  layout = "simple",
  stats,
}: {
  shows: Show[];
  layout?: string;
  stats: Record<string, ShowStats>;
}) {
  const { sort, sortBy, hidden, toggleColumn, filters, setFilter } = useLibraryTable(
    layout,
    columns,
  );
  const visibleColumns = columns.filter((column) => !hidden.includes(column));
  const qualities = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities: { values: { value: number; name: string }[] } }>("config/consts"),
  });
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
  const sorted = shows
    .filter((show) =>
      Object.entries(filters).every(([column, filter]) =>
        String(value(show, column)).toLowerCase().includes(filter.toLowerCase()),
      ),
    )
    .sort(
      (a, b) =>
        String(value(a, sort.key)).localeCompare(String(value(b, sort.key)), undefined, {
          numeric: true,
        }) * sort.direction,
    );
  return (
    <div className={`table-scroll legacy-library-table layout-${layout}`}>
      <LibraryColumns columns={columns} hidden={hidden} onToggle={toggleColumn} />
      <table>
        <thead>
          <tr>
            {visibleColumns.map((column) => (
              <th
                key={column}
                aria-sort={
                  sort.key === column ? (sort.direction === 1 ? "ascending" : "descending") : "none"
                }
              >
                <button type="button" className="plain-button" onClick={() => sortBy(column)}>
                  {column}
                </button>
              </th>
            ))}
          </tr>
          <tr>
            {visibleColumns.map((column) => (
              <th key={column}>
                {["Show", "Network", "Indexer", "Quality", "Active", "Status", "Xem"].includes(
                  column,
                ) && (
                  <input
                    aria-label={`Filter ${column}`}
                    value={filters[column] ?? ""}
                    onChange={(event) => setFilter(column, event.target.value)}
                  />
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((show) => (
            <tr key={show.id.slug}>
              {visibleColumns.map((column) => (
                <td key={column}>
                  {column === "Show" ? (
                    <AppLink href={showPath(show.id.slug)}>
                      {layout !== "simple" && (
                        <ShowPoster
                          slug={show.id.slug}
                          title={show.title}
                          type={layout === "banner" ? "banner" : "poster"}
                        />
                      )}
                      <span className={layout === "banner" ? "visually-hidden" : ""}>
                        {show.title}
                      </span>
                    </AppLink>
                  ) : column === "Network" ? (
                    <ShowNetwork network={show.network} />
                  ) : column === "Indexer" ? (
                    <ShowExternalLinks show={show} />
                  ) : column === "Downloads" ? (
                    <span className="show-downloads">
                      <progress
                        aria-label={`${show.title} downloaded episodes`}
                        value={stats[show.id.slug]?.epDownloaded ?? 0}
                        max={stats[show.id.slug]?.epTotal || 1}
                      />
                      {stats[show.id.slug]?.epDownloaded ?? 0} / {stats[show.id.slug]?.epTotal ?? 0}
                    </span>
                  ) : column === "Active" || column === "Xem" ? (
                    <img
                      width={16}
                      height={16}
                      src={`${webRoot}/images/${value(show, column)}16.png`}
                      alt={String(value(show, column))}
                    />
                  ) : column === "Size" ? (
                    `${(Number(value(show, column)) / 1024 ** 3).toFixed(1)} GB`
                  ) : (
                    value(show, column)
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
