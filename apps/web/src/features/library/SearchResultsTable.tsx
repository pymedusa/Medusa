import { flexRender } from "@tanstack/react-table";
import { searchResultRowId, useSearchResultsTable } from "./use-search-results-table";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { webRequest } from "../../lib/api";
import { errorText } from "./library-data";
import type { SearchResult } from "./search-data";

export function SearchResultsTable({ results }: { results: SearchResult[] }) {
  const client = useQueryClient();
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
  const table = useSearchResultsTable(results, download.isPending, snatched, download.mutate);
  const releaseColumn = table.getColumn("release");
  return (
    <section className="panel">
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
            value={table.state.sorting[0]?.id ?? "seeders"}
            onChange={(event) =>
              table.setSorting([{ id: event.target.value, desc: event.target.value !== "release" }])
            }
          >
            <option value="seeders">Most seeders</option>
            <option value="size">Largest size</option>
            <option value="release">Release name</option>
          </select>
        </label>
      </div>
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
                    {flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id}>
                {row.getAllCells().map((cell) => (
                  <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!table.getRowModel().rows.length && (
        <p>No cached releases match. Run a search to ask your configured providers for results.</p>
      )}
    </section>
  );
}
