import { AppLink } from "../../components/AppLink";
import type { Show } from "../../lib/types";
import { ShowPoster } from "./ShowPoster";
import { showPath } from "./library-data";

export function ShowCard({ show }: { show: Show }) {
  return (
    <article className="panel show-card">
      <AppLink href={showPath(show.id.slug)}>
        <ShowPoster slug={show.id.slug} title={show.title} />
        <h2>{show.title}</h2>
      </AppLink>
      <p className="muted">{[show.network, show.status].filter(Boolean).join(" · ")}</p>
      <p>{show.config?.paused ? "Monitoring paused" : "Monitoring active"}</p>
      {typeof show.airs === "string" && <p className="muted">{show.airs}</p>}
    </article>
  );
}
