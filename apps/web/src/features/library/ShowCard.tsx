import { AppLink } from "../../components/AppLink";
import type { Show } from "../../lib/types";
import { ShowPoster } from "./ShowPoster";
import { showPath, type ShowStats } from "./library-data";

export function ShowCard({
  show,
  layout = "poster",
  stats,
}: {
  show: Show;
  layout?: string;
  stats?: ShowStats;
}) {
  return (
    <article className="legacy-show-poster">
      <AppLink href={showPath(show.id.slug)}>
        <ShowPoster
          slug={show.id.slug}
          title={show.title}
          type={layout === "banner" ? "banner" : "poster"}
        />
        <div className="show-poster-footer">
          {stats && stats.epTotal > 0 && (
            <progress
              aria-label={`${show.title} downloaded episodes`}
              max={stats.epTotal}
              value={stats.epDownloaded}
            />
          )}
          <h2 className="show-title">{show.title}</h2>
          <p className="show-date">
            {show.config?.paused ? "Paused" : String(show.nextAirDate ?? show.status ?? "")}
          </p>
          <p className="show-network">
            {stats
              ? `${stats.epDownloaded}${stats.epSnatched ? `+${stats.epSnatched}` : ""} / ${stats.epTotal} · `
              : ""}
            {show.network}
          </p>
        </div>
      </AppLink>
    </article>
  );
}
