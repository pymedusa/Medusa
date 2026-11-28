import type { AddShowSettings } from "./add-show-defaults";
import { queryKeys } from "../../lib/query-keys";
import { useState } from "react";
import { useForm } from "@tanstack/react-form";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { errorText, type IndexerResult } from "./library-data";

type SearchRow = [string, number, string, number, string, string, string, string, unknown];
export function ShowSearchForm({
  initialQuery = "",
  onSelect,
}: {
  initialQuery?: string;
  onSelect: (show: IndexerResult) => void;
}) {
  const settings = useQuery({
    queryKey: ["root-dirs"],
    queryFn: () => api<AddShowSettings>("config/main"),
  });
  const [submitted, setSubmitted] = useState<{
    query: string;
    indexer: string;
    language: string;
  } | null>(null);
  const search = useQuery({
    queryKey: queryKeys.indexerSearch(submitted ?? {}),
    enabled: submitted !== null,
    queryFn: () =>
      api<{ results: SearchRow[] }>(
        `internal/searchIndexersForShowName?${new URLSearchParams({ query: submitted?.query ?? "", indexerId: submitted?.indexer ?? "0", language: submitted?.language ?? "en" })}`,
      ),
  });
  const form = useForm({
    defaultValues: {
      query: initialQuery,
      indexer: String(settings.data?.indexerDefault ?? 0),
      language: settings.data?.indexerDefaultLanguage ?? "en",
    },
    validators: {
      onChange: z.object({
        query: z.string().min(1, "Enter a show name"),
        indexer: z.string(),
        language: z.string().min(2),
      }),
    },
    onSubmit: ({ value }) => setSubmitted(value),
  });
  return (
    <section className="panel">
      <h2>Find a show</h2>
      <form
        className="toolbar"
        onSubmit={(event) => {
          event.preventDefault();
          void form.handleSubmit();
        }}
      >
        <form.Field name="query">
          {(field) => (
            <label className="field">
              Show name or indexer ID
              <input
                type="search"
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                required
              />
            </label>
          )}
        </form.Field>
        <form.Field name="indexer">
          {(field) => (
            <label className="field">
              Indexer
              <select
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
              >
                <option value="0">All indexers</option>
                <option value="1">TVDB</option>
                <option value="3">TVmaze</option>
                <option value="4">TMDB</option>
              </select>
            </label>
          )}
        </form.Field>
        <form.Field name="language">
          {(field) => (
            <label className="field">
              Language
              <input
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                minLength={2}
                maxLength={3}
                required
              />
            </label>
          )}
        </form.Field>
        <button
          className="button"
          type="submit"
          disabled={search.isFetching || !settings.isSuccess}
        >
          {search.isFetching ? "Searching…" : "Search"}
        </button>
      </form>
      {settings.error && (
        <p role="alert" className="error">
          {errorText(settings.error)}
        </p>
      )}
      {search.error && (
        <p className="error" role="alert">
          {errorText(search.error)}
        </p>
      )}
      {search.isSuccess && search.data.results.length === 0 && (
        <p>No shows found. Try another name or indexer.</p>
      )}
      <ul className="result-list">
        {search.data?.results.map((row) => (
          <li className="toolbar" key={`${row[1]}-${row[3]}`}>
            <div>
              <strong>{row[4]}</strong>
              <p className="muted">
                {row[0]} · {row[5]} · {row[6]}
              </p>
            </div>
            <button
              type="button"
              className="button secondary"
              disabled={!!row[8]}
              onClick={() =>
                onSelect({
                  indexer: row[0].toLowerCase().replace("v2", ""),
                  indexerId: row[1],
                  id: row[3],
                  title: row[4],
                  date: row[5],
                  network: row[6],
                  added: !!row[8],
                  language: submitted?.language,
                })
              }
            >
              {row[8] ? "Already in library" : "Select show"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
