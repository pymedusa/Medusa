import { queryKeys } from "../../lib/query-keys";
import { AppLink } from "../../components/AppLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { errorText } from "./library-data";

interface RecommendedShow {
  source: number;
  seriesId: number;
  title: string;
  rating: number;
  plot?: string;
  genres?: string[];
  showInLibrary?: boolean;
  subcat?: string;
}
export function RecommendationsPage() {
  const client = useQueryClient();
  const [source, setSource] = useState("");
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState("");
  const shows = useQuery({
    queryKey: queryKeys.recommended({ source, page }),
    queryFn: () =>
      api<RecommendedShow[]>(`recommended${source ? "/" + source : ""}?limit=40&page=${page}`),
  });
  const refresh = useMutation({
    mutationFn: () => api(`recommended/${source}`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["recommended"] }),
  });
  const visible = shows.data?.filter((show) =>
    show.title.toLowerCase().includes(filter.toLowerCase()),
  );
  return (
    <section>
      <div className="page-heading">
        <h1>Discover shows</h1>
        <AppLink href="/home">Your library</AppLink>
      </div>
      <div className="toolbar panel">
        <label className="field">
          Recommendations from
          <select
            value={source}
            onChange={(event) => {
              setSource(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All sources</option>
            {["imdb", "trakt", "anidb", "anilist"].map((value) => (
              <option value={value} key={value}>
                {value.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Filter this page
          <input type="search" value={filter} onChange={(event) => setFilter(event.target.value)} />
        </label>
        <button
          className="button secondary"
          type="button"
          disabled={!source || refresh.isPending}
          onClick={() => refresh.mutate()}
        >
          Refresh source
        </button>
      </div>
      {refresh.isSuccess && (
        <output>Recommendations refresh queued. New results will appear when it completes.</output>
      )}
      {(shows.error || refresh.error) && (
        <p className="error" role="alert">
          {errorText(shows.error || refresh.error)}
        </p>
      )}
      {shows.isPending && <output>Loading recommendations…</output>}
      <div className="show-grid">
        {visible?.map((show) => (
          <article className="panel show-card" key={`${show.source}-${show.seriesId}`}>
            <h2>{show.title}</h2>
            <p className="muted">
              Rating {show.rating.toFixed(1)} · {show.genres?.join(", ")}
            </p>
            <p>{show.plot || "No overview available."}</p>
            {show.showInLibrary ? (
              <span className="success">In your library</span>
            ) : (
              <AppLink
                className="button"
                href={`/addShows/newShow?showName=${encodeURIComponent(show.title)}`}
              >
                Find and add show
              </AppLink>
            )}
          </article>
        ))}
      </div>
      {!shows.isPending && visible?.length === 0 && (
        <p className="panel">No recommendations found. Select a source and refresh it.</p>
      )}
      <nav className="toolbar" aria-label="Recommendation pages">
        <button
          type="button"
          className="button secondary"
          disabled={page === 1 || shows.isFetching}
          onClick={() => setPage((value) => value - 1)}
        >
          Previous
        </button>
        <span>Page {page}</span>
        <button
          type="button"
          className="button secondary"
          disabled={!shows.data || shows.data.length < 40 || shows.isFetching}
          onClick={() => setPage((value) => value + 1)}
        >
          Next
        </button>
      </nav>
    </section>
  );
}
