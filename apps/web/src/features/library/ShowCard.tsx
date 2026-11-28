import { ShowNetwork } from "./ShowNetwork";
import { DisplayDate } from "../../components/DisplayDate";
import { AppLink } from "../../components/AppLink";
import type { Show } from "../../lib/types";
import { ShowQuality } from "./ShowQuality";
import { ShowPoster } from "./ShowPoster";
import { showPath, type ShowStats } from "./library-data";

export function ShowCard({
  show,
  layout = "poster",
  stats,
  index,
  total,
}: {
  show: Show;
  layout?: string;
  stats?: ShowStats;
  index?: number;
  total?: number;
}) {
  const quality = show.config?.qualities as { allowed?: number[] } | undefined;
  return (
    <article
      className="legacy-show-poster"
      data-index={index}
      aria-posinset={index === undefined ? undefined : index + 1}
      aria-setsize={total}
    >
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
            {show.config?.paused ? (
              "Paused"
            ) : (
              <DisplayDate value={show.nextAirDate} empty={String(show.status ?? "")} />
            )}
          </p>
          <p className="show-network">
            {stats
              ? `${stats.epDownloaded}${stats.epSnatched ? `+${stats.epSnatched}` : ""} / ${stats.epTotal} · `
              : ""}
            <ShowNetwork network={show.network} />
          </p>
          {quality?.allowed && <ShowQuality values={quality.allowed} />}
        </div>
      </AppLink>
    </article>
  );
}
