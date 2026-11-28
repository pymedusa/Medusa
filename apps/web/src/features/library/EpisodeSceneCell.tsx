import { useState } from "react";
import { SceneNumberingForm } from "./SceneNumberingForm";
import type { Episode } from "./library-data";
export function EpisodeSceneCell({
  slug,
  episode,
  absolute = false,
}: {
  slug: string;
  episode: Episode;
  absolute?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details className="episode-scene" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary
        aria-label={`Edit scene numbering for ${episode.slug}${absolute ? " absolute" : ""}`}
      >
        {absolute
          ? (episode.scene?.absoluteNumber ?? episode.absoluteNumber ?? "—")
          : `${episode.scene?.season ?? episode.season}x${episode.scene?.episode ?? episode.episode}`}
      </summary>
      {open && <SceneNumberingForm slug={slug} episode={episode} anime={absolute} />}
    </details>
  );
}
