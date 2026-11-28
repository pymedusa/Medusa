import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fetchAll } from "../../lib/api";
import { jsonBody, message, slug } from "../activity/data";
import type { Row } from "../activity/data";
import { ChangeIndexerTable } from "./ChangeIndexerTable";
import type { RowSelectionState } from "@tanstack/react-table";
import type { IndexerChoice } from "./ChangeIndexerFields";
const indexers = ["tvdb", "tvmaze", "tmdb", "imdb"];
export function ChangeIndexerPage() {
  const client = useQueryClient();
  const [filters, setFilters] = useState(indexers);
  const [selection, setSelection] = useState<RowSelectionState>({});
  const [choices, setChoices] = useState<Record<string, IndexerChoice>>({});
  const query = useQuery({
    queryKey: ["manage-shows"],
    queryFn: () => fetchAll<Row>("series?detailed=true"),
  });
  const shows = (query.data ?? []).filter((show) =>
    filters.some((indexer) => slug(show).startsWith(indexer)),
  );
  const selected = shows.filter((show) => selection[slug(show)]);
  const mutation = useMutation({
    mutationFn: async () =>
      Promise.all(
        selected.map(async (show) => {
          const id = slug(show);
          const choice = choices[id] ?? { indexer: "tvdb", identifier: "" };
          try {
            await api(
              "series/changeindexer",
              jsonBody({ oldSlug: id, newSlug: choice.indexer + choice.identifier }),
            );
            return { id, status: "Queued" };
          } catch (error) {
            return { id, status: message(error) };
          }
        }),
      ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["system-status"] });
    },
  });
  const invalid = selected.some((show) => !/^\d+$/.test(choices[slug(show)]?.identifier ?? ""));
  return (
    <section>
      <div className="page-heading">
        <h1>Change show indexer</h1>
      </div>
      <div className="toolbar">
        <span>{selected.length} Shows selected</span>
        <button
          type="button"
          className="button"
          disabled={!selected.length || invalid || mutation.isPending}
          onClick={() => mutation.mutate()}
        >
          {mutation.isPending ? "Starting…" : "Start"}
        </button>
        {indexers.map((indexer) => (
          <label key={indexer}>
            <input
              type="checkbox"
              checked={filters.includes(indexer)}
              onChange={(event) =>
                setFilters((current) =>
                  event.target.checked
                    ? [...current, indexer]
                    : current.filter((item) => item !== indexer),
                )
              }
            />
            {indexer}
          </label>
        ))}
      </div>
      {invalid && <p className="muted">Enter a numeric show ID for every selected show.</p>}
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
      <div className="table-wrap">
        <ChangeIndexerTable
          shows={shows}
          choices={choices}
          setChoices={setChoices}
          selection={selection}
          setSelection={setSelection}
          results={mutation.data}
        />
        {!query.isPending && shows.length === 0 && (
          <p className="muted">No shows match the selected indexers.</p>
        )}
      </div>
    </section>
  );
}
