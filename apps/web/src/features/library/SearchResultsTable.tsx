import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { webRequest } from "../../lib/api";
import { errorText } from "./library-data";
import type { SearchResult } from "./search-data";

export function SearchResultsTable({ results }: { results: SearchResult[] }) {
  const client = useQueryClient();
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState("seeders");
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
      return result.identifier;
    },
    onSuccess: (id) => {
      setSnatched((values) => [...values, id]);
      void client.invalidateQueries({ queryKey: ["show-history"] });
    },
  });
  const visible = results
    .filter((result) => result.release.toLowerCase().includes(filter.toLowerCase()))
    .sort((a, b) =>
      sort === "size"
        ? b.size - a.size
        : sort === "release"
          ? a.release.localeCompare(b.release)
          : b.seeders - a.seeders,
    );
  return (
    <section className="panel">
      <h2>Available releases</h2>
      <div className="toolbar">
        <label className="field">
          Filter releases
          <input type="search" value={filter} onChange={(event) => setFilter(event.target.value)} />
        </label>
        <label className="field">
          Sort
          <select value={sort} onChange={(event) => setSort(event.target.value)}>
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
            <tr>
              <th>Release</th>
              <th>Provider</th>
              <th>Size</th>
              <th>Seeders</th>
              <th>Published</th>
              <th>Download</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((result) => (
              <tr key={`${result.provider.id}-${result.identifier}`}>
                <td>{result.release}</td>
                <td>{result.provider.name}</td>
                <td>
                  {result.size > 0 ? `${(result.size / 1024 ** 3).toFixed(2)} GB` : "Unknown"}
                </td>
                <td>{result.seeders < 0 ? "Unknown" : result.seeders}</td>
                <td>
                  {result.pubdate ? new Date(result.pubdate).toLocaleDateString() : "Unknown"}
                </td>
                <td>
                  <button
                    type="button"
                    className="button secondary"
                    disabled={download.isPending || snatched.includes(result.identifier)}
                    onClick={() => download.mutate(result)}
                  >
                    {snatched.includes(result.identifier) ? "Sent" : "Download"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!visible.length && (
        <p>No cached releases match. Run a search to ask your configured providers for results.</p>
      )}
    </section>
  );
}
