import { AppLink } from "../../components/AppLink";
import type { Show } from "../../lib/types";
import { showPath } from "./library-data";
import { ShowPoster } from "./ShowPoster";

export function LibraryShowLink({ show, layout }: { show: Show; layout: string }) {
  return (
    <AppLink href={showPath(show.id.slug)}>
      {layout !== "simple" && (
        <ShowPoster
          slug={show.id.slug}
          title={show.title}
          type={layout === "banner" ? "banner" : "poster"}
        />
      )}
      <span className={layout === "banner" ? "sr-only" : ""}>{show.title}</span>
    </AppLink>
  );
}
