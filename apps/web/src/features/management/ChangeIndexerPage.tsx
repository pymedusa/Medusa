import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fetchAll } from "../../lib/api";
import { jsonBody, message, slug } from "../activity/data";
import type { Row } from "../activity/data";
import { ChangeIndexerRow } from "./ChangeIndexerRow";
import type { IndexerChoice } from "./ChangeIndexerRow";
const indexers = ["tvdb", "tvmaze", "tmdb", "imdb"];
const emptyChoice: IndexerChoice = { selected: false, indexer: "tvdb", identifier: "" };
export function ChangeIndexerPage() {
  const client = useQueryClient();
  const [filters, setFilters] = useState(indexers);
  const [choices, setChoices] = useState<Record<string, IndexerChoice>>({});
  const query = useQuery({
    queryKey: ["manage-shows"],
    queryFn: () => fetchAll<Row>("series?detailed=true"),
  });
  const shows = (query.data ?? []).filter((show) =>
    filters.some((indexer) => slug(show).startsWith(indexer)),
  );
  const selected = shows.filter((show) => choices[slug(show)]?.selected);
  const mutation = useMutation({
    mutationFn: async () =>
      Promise.all(
        selected.map(async (show) => {
          const id = slug(show);
          const choice = choices[id];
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
  const invalid = selected.some((show) => !/^\d+$/.test(choices[slug(show)].identifier));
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
        <table>
          <caption className="sr-only">Change show indexers</caption>
          <thead>
            <tr>
              <th scope="col">
                <input
                  type="checkbox"
                  aria-label="Select all shows"
                  checked={shows.length > 0 && selected.length === shows.length}
                  onChange={(event) =>
                    setChoices((current) => ({
                      ...current,
                      ...Object.fromEntries(
                        shows.map((show) => [
                          slug(show),
                          {
                            ...(current[slug(show)] ?? emptyChoice),
                            selected: event.target.checked,
                          },
                        ]),
                      ),
                    }))
                  }
                />
              </th>
              <th scope="col">Show</th>
              <th scope="col">Current indexer</th>
              <th scope="col">New indexer</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {shows.map((show) => (
              <ChangeIndexerRow
                key={slug(show)}
                show={show}
                choice={choices[slug(show)] ?? emptyChoice}
                onChange={(value) => setChoices((current) => ({ ...current, [slug(show)]: value }))}
                status={mutation.data?.find((result) => result.id === slug(show))?.status}
              />
            ))}
          </tbody>
        </table>
        {!query.isPending && shows.length === 0 && (
          <p className="muted">No shows match the selected indexers.</p>
        )}
      </div>
    </section>
  );
}
