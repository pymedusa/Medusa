import type { Episode } from "./library-data";
import { webRoot } from "../../lib/api";
export function EpisodeTitleCell({ episode }: { episode: Episode }) {
  return (
    <span className="episode-title-cell">
      {episode.description && (
        <details className="episode-plot">
          <summary aria-label={`Plot for ${episode.title}`}>
            <img src={`${webRoot}/images/info32.png`} width={16} height={16} alt="" />
          </summary>
          <p>{episode.description}</p>
        </details>
      )}
      {episode.title || "Untitled episode"}
    </span>
  );
}
