import type { ShowStats } from "./library-data";
import { AppLink } from "../../components/AppLink";
import type { Show } from "../../lib/types";
import { LibraryTable } from "./LibraryTable";
import { LibraryPosterGrid } from "./LibraryPosterGrid";

export function LibraryResults({
  stats,
  shows,
  total,
  failed,
  loading,
  layout,
  posterSize,
}: {
  stats: Record<string, ShowStats>;
  shows: Show[];
  total: number;
  failed: boolean;
  loading: boolean;
  layout: string;
  posterSize: number;
}) {
  if (failed)
    return (
      <p className="error" role="alert">
        Could not load your library. Check the server connection and refresh this page.
      </p>
    );
  if (loading) return <output>Loading shows…</output>;
  if (!total)
    return (
      <p className="library-empty">
        Please add a show <AppLink href="/addShows">here</AppLink> to get started
      </p>
    );
  if (!shows.length) return <p className="library-empty">No shows match your filter.</p>;
  if (layout !== "poster")
    return <LibraryTable key={layout} shows={shows} layout={layout} stats={stats} />;
  return <LibraryPosterGrid shows={shows} stats={stats} posterSize={posterSize} />;
}
