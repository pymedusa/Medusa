import { useState } from "react";
import { webRoot } from "../../lib/api";
import { EpisodeSubtitles } from "./EpisodeSubtitles";
import type { Episode } from "./library-data";
export function EpisodeSubtitlesCell({ slug, episode }: { slug: string; episode: Episode }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="episode-subtitle-tools"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary aria-label={`Subtitles for ${episode.slug}`}>
        {episode.subtitles?.length ? (
          episode.subtitles.map((language) => (
            <img
              key={language}
              src={`${webRoot}/images/subtitles/flags/${encodeURIComponent(language)}.png`}
              alt={language}
              title={language}
              width={16}
              height={11}
            />
          ))
        ) : (
          <img
            src={`${webRoot}/images/closed_captioning.png`}
            alt="Search subtitles"
            width={16}
            height={16}
          />
        )}
      </summary>
      {open && <EpisodeSubtitles slug={slug} episode={episode} />}
    </details>
  );
}
