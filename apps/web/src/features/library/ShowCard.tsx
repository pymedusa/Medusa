import { AppLink } from "../../components/AppLink";
import type { Show } from "../../lib/types";
import { ShowPoster } from "./ShowPoster";
import { showPath } from "./library-data";

export function ShowCard({ show, layout = "poster" }: { show: Show; layout?: string }) {
  return (
    <article className="legacy-show-poster">
      <AppLink href={showPath(show.id.slug)}>
        <ShowPoster
          slug={show.id.slug}
          title={show.title}
          type={layout === "banner" ? "banner" : "poster"}
        />
        <div className="show-poster-footer">
          <h2 className="show-title">{show.title}</h2>
          <p className="show-date">
            {show.config?.paused ? "Paused" : String(show.nextAirDate ?? show.status ?? "")}
          </p>
          <p className="show-network">{show.network}</p>
        </div>
      </AppLink>
    </article>
  );
}
