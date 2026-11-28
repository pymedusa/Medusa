import { useLiveQuery } from "@tanstack/react-db";
import { useState, type CSSProperties } from "react";
import { AppLink } from "../../components/AppLink";
import { showsCollection } from "../../lib/collections";
import { ShowCard } from "./ShowCard";
import { showPath } from "./library-data";
import "./library.css";

export function LibraryPage() {
  const [filter, setFilter] = useState("");
  const [direction, setDirection] = useState("ascending");
  const [sort, setSort] = useState("title");
  const [layout, setLayout] = useState("poster");
  const [posterSize, setPosterSize] = useState(175);
  const query = useLiveQuery({ query: (q) => q.from({ shows: showsCollection }) });
  const shows = query.data ?? [];
  const visible = shows
    .filter((show) => show.title.toLowerCase().includes(filter.toLowerCase()))
    .sort((a, b) => {
      const left =
        sort === "network"
          ? (a.network ?? "")
          : sort === "status"
            ? (a.status ?? "")
            : sort === "nextAirDate"
              ? String(a.nextAirDate ?? "")
              : a.title;
      const right =
        sort === "network"
          ? (b.network ?? "")
          : sort === "status"
            ? (b.status ?? "")
            : sort === "nextAirDate"
              ? String(b.nextAirDate ?? "")
              : b.title;
      return left.localeCompare(right) * (direction === "ascending" ? 1 : -1);
    });
  return (
    <section id="home" className="legacy-library">
      <div className="home-header-controls">
        <h1>Show List</h1>
        <label className="show-layout-label">
          Layout:{" "}
          <select
            aria-label="Layout"
            value={layout}
            onChange={(event) => setLayout(event.target.value)}
          >
            <option value="poster">Poster</option>
            <option value="small">Small Poster</option>
            <option value="banner">Banner</option>
            <option value="simple">Simple</option>
          </select>
        </label>
      </div>
      <div className="poster-ui-controls">
        <div className="poster-filter-controls">
          <input
            aria-label="Filter Show Name"
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            placeholder="Filter Show Name"
          />
          <select
            aria-label="Sort direction"
            value={direction}
            onChange={(event) => setDirection(event.target.value)}
          >
            <option value="ascending">Ascending</option>
            <option value="descending">Descending</option>
          </select>
        </div>
        <div className="poster-display-controls">
          <label>
            Poster Size:{" "}
            <input
              aria-label="Poster Size"
              type="range"
              min={100}
              max={250}
              value={posterSize}
              onChange={(event) => setPosterSize(Number(event.target.value))}
            />
          </label>
          <select
            aria-label="Sort shows by"
            value={sort}
            onChange={(event) => setSort(event.target.value)}
          >
            <option value="title">Name</option>
            <option value="network">Network</option>
            <option value="status">Status</option>
            <option value="nextAirDate">Next Episode</option>
          </select>
        </div>
      </div>
      {query.isLoadingError ? (
        <p className="error" role="alert">
          Could not load your library. Check the server connection and refresh this page.
        </p>
      ) : query.isLoading ? (
        <p role="status">Loading shows…</p>
      ) : shows.length === 0 ? (
        <p className="library-empty">
          Please add a show <AppLink href="/addShows">here</AppLink> to get started
        </p>
      ) : visible.length === 0 ? (
        <p className="library-empty">No shows match your filter.</p>
      ) : layout === "simple" ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Show Name</th>
                <th>Network</th>
                <th>Status</th>
                <th>Next Episode</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((show) => (
                <tr key={show.id.slug}>
                  <td>
                    <AppLink href={showPath(show.id.slug)}>{show.title}</AppLink>
                  </td>
                  <td>{show.network}</td>
                  <td>{show.config?.paused ? "Paused" : show.status}</td>
                  <td>{String(show.nextAirDate ?? "")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div
          className={`legacy-poster-grid layout-${layout}`}
          style={{ "--poster-size": `${layout === "small" ? 100 : posterSize}px` } as CSSProperties}
        >
          {visible.map((show) => (
            <ShowCard key={show.id.slug} show={show} layout={layout} />
          ))}
        </div>
      )}
    </section>
  );
}
