import { queryKeys } from "../../lib/query-keys";
import { ShowHistory } from "./ShowHistory";
import { AppLink } from "../../components/AppLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useShowDocument } from "../../lib/use-show-document";
import { api } from "../../lib/api";
import { SearchResultsTable } from "./SearchResultsTable";
import { errorText, json, showPath } from "./library-data";
import { getSearchResults } from "./search-data";

export function SearchPage({ slug }: { slug: string }) {
  const show = useShowDocument(slug);
  const params = new URLSearchParams(window.location.search);
  const initial = `s${(params.get("season") ?? "1").padStart(2, "0")}${params.get("manual_search_type") === "season" || !params.has("episode") ? "" : "e" + (params.get("episode") ?? "").padStart(2, "0")}`;
  const [selection, setSelection] = useState(initial);
  const [active, setActive] = useState(initial);
  const client = useQueryClient();
  const match = /^s(\d+)(?:e(\d+))?$/i.exec(active);
  const results = useQuery({
    queryKey: queryKeys.releaseResults({ slug, selection: active }),
    queryFn: () =>
      getSearchResults(slug, Number(match?.[1]), match?.[2] ? Number(match[2]) : undefined),
    enabled: !!match,
    refetchInterval: 10000,
  });
  const search = useMutation({
    mutationFn: () =>
      api(
        "search/manual",
        json("PUT", {
          showSlug: slug,
          options: {},
          [match?.[2] ? "episodes" : "season"]: [active.toLowerCase()],
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.releaseResults({ slug }) }),
  });
  return (
    <section>
      <AppLink href={showPath(slug)}>← Back to show</AppLink>
      <h1>Manual release search</h1>
      <div className="panel">
        <form
          className="toolbar"
          onSubmit={(event) => {
            event.preventDefault();
            if (/^s\d+(e\d+)?$/i.test(selection)) setActive(selection);
          }}
        >
          <label className="field">
            Season or episode
            <input
              value={selection}
              onChange={(event) => setSelection(event.target.value)}
              pattern="[sS][0-9]+([eE][0-9]+)?"
              required
              aria-describedby="episode-hint"
            />
            <span id="episode-hint" className="muted">
              For example s01 for a season pack or s01e03 for an episode.
            </span>
          </label>
          <button className="button secondary" type="submit">
            Load cached results
          </button>
        </form>
        <button
          className="button"
          type="button"
          disabled={!match || search.isPending}
          onClick={() => search.mutate()}
        >
          Search providers for {active}
        </button>
        {search.isSuccess && <output>Search queued. Results refresh every ten seconds.</output>}
        {(search.error || results.error) && (
          <p role="alert" className="error">
            {errorText(search.error || results.error)}
          </p>
        )}
        {results.isPending && <output>Loading provider results…</output>}
      </div>
      {match && (
        <ShowHistory
          slug={slug}
          season={Number(match[1])}
          episode={match[2] ? Number(match[2]) : undefined}
        />
      )}
      <SearchResultsTable
        results={results.data ?? []}
        show={show.data?.id ? show.data : undefined}
      />
    </section>
  );
}
