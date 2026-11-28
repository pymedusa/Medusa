import { webRoot } from "../../lib/api";
import { errorText, type Episode } from "./library-data";
import { useEpisodeOperations } from "./useEpisodeOperations";
export function EpisodeStatusCell({
  slug,
  episode,
  quality,
  qualityKey,
}: {
  slug: string;
  episode: Episode;
  quality: string;
  qualityKey: string;
}) {
  const update = useEpisodeOperations(slug);
  return (
    <span className="episode-status-cell">
      {!!episode.quality && <span className={`episode-quality ${qualityKey}`}>{quality}</span>}{" "}
      {episode.status}
      {episode.status !== "Unaired" && (
        <button
          type="button"
          className="plain-button"
          aria-label={`${episode.watched ? "Mark unwatched" : "Mark watched"} ${episode.slug}`}
          disabled={update.isPending}
          onClick={() =>
            update.mutate({
              action: "patch",
              episodes: [episode.slug],
              patch: { watched: !episode.watched },
            })
          }
        >
          <img
            src={`${webRoot}/images/${episode.watched ? "" : "not"}watched.png`}
            alt={episode.watched ? "Watched" : "Unwatched"}
            width={16}
            height={16}
          />
        </button>
      )}
      {update.error && <span role="alert">{errorText(update.error)}</span>}
    </span>
  );
}
