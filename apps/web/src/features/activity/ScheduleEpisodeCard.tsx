import { DisplayDate } from "../../components/DisplayDate";
import { AppLink } from "../../components/AppLink";
import { ShowPoster } from "../library/ShowPoster";
import { text } from "./data";
import type { Row } from "./data";
export function ScheduleEpisodeCard({
  episode,
  banner = false,
}: {
  episode: Row;
  banner?: boolean;
}) {
  return (
    <article className={banner ? "schedule-banner" : "schedule-poster"}>
      <ShowPoster
        slug={String(episode.showSlug)}
        title={String(episode.showName)}
        type={banner ? "banner" : "poster"}
      />
      <div>
        <h2>
          <AppLink
            href={`/home/displayShow?showslug=${encodeURIComponent(String(episode.showSlug))}`}
          >
            {text(episode.showName)}
          </AppLink>
        </h2>
        <p>
          <strong>{text(episode.episodeSlug)}</strong> {text(episode.epName)}
        </p>
        <p>
          <DisplayDate value={episode.localAirTime} /> · {text(episode.network)}
        </p>
        <p className="muted">{text(episode.runtime)} min</p>
        {episode.epPlot ? (
          <details>
            <summary>Episode summary</summary>
            <p>{text(episode.epPlot)}</p>
          </details>
        ) : null}
        <AppLink
          href={`/home/snatchSelection?showslug=${encodeURIComponent(String(episode.showSlug))}&episodes=${encodeURIComponent(String(episode.episodeSlug))}`}
        >
          Search
        </AppLink>
      </div>
    </article>
  );
}
