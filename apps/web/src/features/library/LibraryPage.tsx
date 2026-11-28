import { useLiveQuery } from "@tanstack/react-db";
import { useState } from "react";
import { showsCollection } from "../../lib/collections";
import { LibraryResults } from "./LibraryResults";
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
      const left = String(a[sort] ?? "");
      const right = String(b[sort] ?? "");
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
      <LibraryResults
        shows={visible}
        total={shows.length}
        failed={query.isLoadingError}
        loading={query.isLoading}
        layout={layout}
        posterSize={posterSize}
      />
    </section>
  );
}
