import type { Episode } from "./library-data";
export function EpisodeTitleCell({ episode }: { episode: Episode }) {
  return (
    <span className="episode-title-cell">
      {episode.description && (
        <details className="episode-plot">
          <summary aria-label={`Plot for ${episode.title}`}>ⓘ</summary>
          <p>{episode.description}</p>
        </details>
      )}
      {episode.title || "Untitled episode"}
    </span>
  );
}
