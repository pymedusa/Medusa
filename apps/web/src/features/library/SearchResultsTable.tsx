import { flexRender } from "@tanstack/react-table";
import {
  searchColumns,
  searchResultRowId,
  useSearchResultsTable,
} from "./use-search-results-table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, webRequest } from "../../lib/api";
import { errorText, type LibraryShow } from "./library-data";
import type { SearchResult } from "./search-data";
import { LibraryColumns } from "./LibraryColumns";
import type { ReleaseRules } from "./search-release-rules";
import "./search-results.css";

export function SearchResultsTable({
  results,
  show,
}: {
  results: SearchResult[];
  show?: LibraryShow;
}) {
  const client = useQueryClient();
  const qualities = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities?: { values?: { value: number; name: string }[] } }>("config/consts"),
  });
  const settings = useQuery({
    queryKey: ["search-config"],
    queryFn: () => api<{ filters?: ReleaseRules }>("config/search"),
    enabled: !!show,
  });
  const [snatched, setSnatched] = useState<string[]>([]);
  const download = useMutation({
    mutationFn: async (result: SearchResult) => {
      const response = await webRequest<{ result: string; message?: string }>(
        `home/pickManualSearch?${new URLSearchParams({ provider: result.provider.id, identifier: result.identifier })}`,
      );
      if (response.result !== "success")
        throw new Error(
          response.message ??
            "The download client did not accept this release. Check the activity log.",
        );
      return searchResultRowId(result);
    },
    onSuccess: (id) => {
      setSnatched((values) => [...values, id]);
      void client.invalidateQueries({ queryKey: ["show-history"] });
    },
  });
  const table = useSearchResultsTable(
    results,
    download.isPending,
    snatched,
    download.mutate,
    show,
    settings.data?.filters,
  );
  const releaseColumn = table.getColumn("release");
  return (
    <section className="panel search-results-panel">
      <h2>Available releases</h2>
      <div className="toolbar">
        <label className="field">
          Filter releases
          <input
            type="search"
            value={String(releaseColumn?.getFilterValue() ?? "")}
            onChange={(event) => releaseColumn?.setFilterValue(event.target.value)}
          />
        </label>
        <label className="field">
          Sort
          <select
            value={table.state.sorting[0]?.id ?? "quality"}
            onChange={(event) =>
              table.setSorting([{ id: event.target.value, desc: event.target.value !== "release" }])
            }
          >
            <option value="quality">Highest quality</option>
            <option value="seeders">Most seeders</option>
            <option value="size">Largest size</option>
            <option value="release">Release name</option>
          </select>
        </label>
        <label className="field">
          Filter quality
          <select
            value={String(table.getColumn("quality")?.getFilterValue() ?? "")}
            onChange={(event) =>
              table.getColumn("quality")?.setFilterValue(event.target.value || undefined)
            }
          >
            <option value="">All qualities</option>
            {[...new Set(results.map((result) => result.quality))]
              .sort((a, b) => b - a)
              .map((quality) => (
                <option key={quality} value={quality}>
                  {qualities.data?.qualities?.values?.find((item) => item.value === quality)
                    ?.name ?? quality}
                </option>
              ))}
          </select>
        </label>
        <LibraryColumns
          columns={Object.values(searchColumns)}
          hidden={Object.entries(searchColumns)
            .filter(([id]) => !table.getColumn(id)?.getIsVisible())
            .map(([, label]) => label)}
          onToggle={(label) => {
            const id = Object.entries(searchColumns).find(([, value]) => value === label)?.[0];
            if (id) table.getColumn(id)?.toggleVisibility();
          }}
        />
        {["releaseGroup", "provider"].map((id) => (
          <label className="field" key={id}>
            Filter {searchColumns[id]?.toLowerCase()}
            <input
              value={String(table.getColumn(id)?.getFilterValue() ?? "")}
              onChange={(event) => table.getColumn(id)?.setFilterValue(event.target.value)}
            />
          </label>
        ))}
      </div>
      {settings.error && <p role="alert">{errorText(settings.error)}</p>}
      {download.error && (
        <p role="alert" className="error">
          {errorText(download.error)}
        </p>
      )}
      {download.isSuccess && (
        <output className="success">Release sent to the download client.</output>
      )}
      <div className="table-scroll">
        <table>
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
                        className="plain-button"
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                      >
                        {flexRender(header.column.columnDef.header, header.getContext())}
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
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="toolbar">
        <label>
          Rows per page{" "}
          <select
            value={table.state.pagination.pageSize}
            onChange={(event) => table.setPageSize(Number(event.target.value))}
          >
            {[25, 50, 100, 250, 500].map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={!table.getCanPreviousPage()}
          onClick={() => table.previousPage()}
        >
          Previous
        </button>
        <span>
          Page {table.state.pagination.pageIndex + 1} of {Math.max(1, table.getPageCount())}
        </span>
        <button type="button" disabled={!table.getCanNextPage()} onClick={() => table.nextPage()}>
          Next
        </button>
      </div>
      {!table.getRowModel().rows.length && (
        <p>No cached releases match. Run a search to ask your configured providers for results.</p>
      )}
    </section>
  );
}
