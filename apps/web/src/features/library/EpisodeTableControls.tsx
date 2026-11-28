import type { EpisodeTableInstance } from "./episode-table-features";
export function EpisodeTableControls({
  table,
  search,
  setSearch,
  specials,
}: {
  table: EpisodeTableInstance;
  search: string;
  setSearch: (value: string) => void;
  specials: boolean;
}) {
  return (
    <div className="episode-table-tools">
      <label>
        Search {specials ? "specials" : "episodes"}
        <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
      </label>
      <details className="episode-columns">
        <summary>Columns</summary>
        <div>
          {table
            .getAllLeafColumns()
            .filter((column) => column.getCanHide())
            .map((column) => (
              <label key={column.id}>
                <input
                  type="checkbox"
                  checked={column.getIsVisible()}
                  onChange={column.getToggleVisibilityHandler()}
                />
                {String(column.columnDef.header)}
              </label>
            ))}
        </div>
      </details>
    </div>
  );
}
