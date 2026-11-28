import { saveEpisodePreference, type EpisodeTableInstance } from "./episode-table-features";
export function EpisodePagination({ table }: { table: EpisodeTableInstance }) {
  return (
    <div className="episode-pagination">
      <label>
        Episodes per page
        <select
          value={table.state.pagination.pageSize}
          onChange={(event) => {
            const value = Number(event.target.value);
            table.setPageSize(value);
            saveEpisodePreference("pagination-perPage", value);
          }}
        >
          {[25, 50, 100, 250, 500].map((value) => (
            <option key={value}>{value}</option>
          ))}
        </select>
      </label>
      <span>{table.getFilteredRowModel().rows.length} episodes</span>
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
    </div>
  );
}
