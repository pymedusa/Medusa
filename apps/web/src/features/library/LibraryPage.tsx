import { useLibraryLayout } from "./use-library-layout";
import { useLiveQuery } from "@tanstack/react-db";
import { useMemo, useState } from "react";
import { showsCollection } from "../../lib/collections";
import { LibraryGroups } from "./LibraryGroups";
import { LibraryResults } from "./LibraryResults";
import { LibrarySizingContext } from "./library-sizing-context";
import "./library.css";

export function LibraryPage() {
  const [filter, setFilter] = useState("");
  const {
    stats,
    groups,
    setGroups,
    splitInTabs,
    sortArticle,
    layout,
    direction,
    sort,
    posterSize,
    rootDirs,
    selectedRoot,
    setLayout,
    setDirection,
    setSort,
    setPosterSize,
    setRoot,
    error,
  } = useLibraryLayout();
  const query = useLiveQuery({ query: (q) => q.from({ shows: showsCollection }) });
  const shows = query.data ?? [];
  const visible = useMemo(
    () =>
      (query.data ?? [])
        .filter((show) => show.title.toLowerCase().includes(filter.toLowerCase()))
        .filter(
          (show) =>
            selectedRoot === -1 ||
            String(show.config?.location ?? "").includes(rootDirs[selectedRoot] ?? ""),
        )
        .sort((a, b) => {
          if (sort === "progress") {
            const leftProgress =
              (stats[a.id.slug]?.epDownloaded ?? 0) / (stats[a.id.slug]?.epTotal || 1);
            const rightProgress =
              (stats[b.id.slug]?.epDownloaded ?? 0) / (stats[b.id.slug]?.epTotal || 1);
            return (leftProgress - rightProgress) * (direction === "ascending" ? 1 : -1);
          }
          const left = String(
            a[sort === "name" ? "title" : sort === "date" ? "nextAirDate" : sort] ?? "",
          );
          const right = String(
            b[sort === "name" ? "title" : sort === "date" ? "nextAirDate" : sort] ?? "",
          );
          const titleKey = (value: string) =>
            sort === "name" && !sortArticle ? value.replace(/^(?:the|a|an)\s+/i, "") : value;
          return (
            titleKey(left).localeCompare(titleKey(right)) * (direction === "ascending" ? 1 : -1)
          );
        }),
    [query.data, filter, selectedRoot, rootDirs, sort, stats, direction, sortArticle],
  );
  return (
    <LibrarySizingContext value={shows}>
      <section id="home" className="legacy-library">
        <div className="home-header-controls">
          <h1>Show List</h1>
          {rootDirs.length > 1 && (
            <label className="show-root-label">
              Folder:{" "}
              <select
                aria-label="Library folder"
                value={selectedRoot}
                onChange={(event) => setRoot(Number(event.target.value))}
              >
                <option value={-1}>All Folders</option>
                {rootDirs.map((root, index) => (
                  <option key={root} value={index}>
                    {root}
                  </option>
                ))}
              </select>
            </label>
          )}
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
                min={75}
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
              <option value="name">Name</option>
              <option value="network">Network</option>
              <option value="date">Next episode</option>
              <option value="progress">Progress</option>
              <option value="indexer">Indexer</option>
            </select>
          </div>
        </div>
        {error && (
          <p role="alert" className="error">
            Could not save your display preferences. Please try again.
          </p>
        )}
        {visible.length > 0 && !query.isLoadingError && !query.isLoading ? (
          <LibraryGroups
            shows={visible}
            groups={groups}
            onReorder={setGroups}
            splitInTabs={splitInTabs}
            stats={stats}
            layout={layout}
            posterSize={posterSize}
          />
        ) : (
          <LibraryResults
            stats={stats}
            shows={visible}
            total={shows.length}
            failed={query.isLoadingError}
            loading={query.isLoading}
            layout={layout}
            posterSize={posterSize}
          />
        )}
      </section>
    </LibrarySizingContext>
  );
}
