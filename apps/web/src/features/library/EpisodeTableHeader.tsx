import { flexRender } from "@tanstack/react-table";
import type { EpisodeTableInstance } from "./episode-table-features";
export function EpisodeTableHeader({ table }: { table: EpisodeTableInstance }) {
  return (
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
              {header.column.getCanSort() ? (
                <button
                  type="button"
                  className="plain-button"
                  onClick={header.column.getToggleSortingHandler()}
                >
                  {flexRender(header.column.columnDef.header, header.getContext())}
                  {header.column.getIsSorted() === "asc"
                    ? " ▴"
                    : header.column.getIsSorted() === "desc"
                      ? " ▾"
                      : ""}
                </button>
              ) : (
                flexRender(header.column.columnDef.header, header.getContext())
              )}
            </th>
          ))}
        </tr>
      ))}
      <tr className="episode-column-filters">
        {table.getVisibleLeafColumns().map((column) => (
          <th key={column.id}>
            {column.getCanFilter() && column.id !== "selection" && (
              <input
                type="search"
                aria-label={`Filter ${String(column.columnDef.header)}`}
                value={String(column.getFilterValue() ?? "")}
                onChange={(event) => column.setFilterValue(event.target.value)}
              />
            )}
          </th>
        ))}
      </tr>
    </thead>
  );
}
