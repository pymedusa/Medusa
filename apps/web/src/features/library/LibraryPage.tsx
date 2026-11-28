import { AppLink } from "../../components/AppLink";
import { useLiveQuery } from "@tanstack/react-db";
import { useState } from "react";
import { showsCollection } from "../../lib/collections";
import { ShowCard } from "./ShowCard";

export function LibraryPage() {
  const [filter, setFilter] = useState("");
  const [status, setStatus] = useState("all");
  const [sort, setSort] = useState("title");
  const query = useLiveQuery({ query: (q) => q.from({ shows: showsCollection }) });
  const shows = query.data ?? [];
  const visible = shows
    .filter(
      (show) =>
        show.title.toLowerCase().includes(filter.toLowerCase()) &&
        (status === "all" || (status === "paused" ? show.config?.paused : !show.config?.paused)),
    )
    .sort((a, b) =>
      (sort === "network" ? (a.network ?? "") : a.title).localeCompare(
        sort === "network" ? (b.network ?? "") : b.title,
      ),
    );
  return (
    <section>
      <div className="page-heading">
        <div>
          <h1>Your shows</h1>
          <p className="muted">{shows.length} shows in your library</p>
        </div>
        <AppLink className="button" href="/add-shows">
          Add shows
        </AppLink>
      </div>
      <div className="toolbar panel">
        <label className="field">
          Find a show
          <input
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            placeholder="Search your library"
          />
        </label>
        <label className="field">
          Monitoring
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="all">All shows</option>
            <option value="active">Active</option>
            <option value="paused">Paused</option>
          </select>
        </label>
        <label className="field">
          Sort by
          <select value={sort} onChange={(event) => setSort(event.target.value)}>
            <option value="title">Title</option>
            <option value="network">Network</option>
          </select>
        </label>
        <AppLink href="/recommended">Discover shows</AppLink>
        <AppLink href="/add-shows/existing">Import existing shows</AppLink>
      </div>
      {query.isLoadingError ? (
        <p className="error" role="alert">
          Could not load your library. Check the server connection and refresh this page.
        </p>
      ) : query.isLoading ? (
        <p role="status">Loading your library…</p>
      ) : visible.length === 0 ? (
        <div className="panel">
          <h2>{shows.length ? "No matching shows" : "Your library starts here"}</h2>
          <p>
            {shows.length
              ? "Try another name or monitoring filter."
              : "Add a show to monitor new episodes, or import a library you already have."}
          </p>
          <AppLink className="button" href="/add-shows">
            Find a show
          </AppLink>
        </div>
      ) : (
        <div className="show-grid">
          {visible.map((show) => (
            <ShowCard key={show.id.slug} show={show} />
          ))}
        </div>
      )}
    </section>
  );
}
