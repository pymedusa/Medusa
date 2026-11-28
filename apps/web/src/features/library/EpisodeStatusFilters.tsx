import { overviewStatus, type QualityProfile } from "./episode-table-features";
import type { Episode } from "./library-data";
const overviewCategories = ["Wanted", "Allowed", "Preferred", "Skipped", "Snatched"];
export function EpisodeStatusFilters({
  episodes,
  hidden,
  setHidden,
  qualities,
}: {
  episodes: Episode[];
  hidden: string[];
  setHidden: (value: string[]) => void;
  qualities?: QualityProfile;
}) {
  const counts = new Map<string, number>();
  for (const episode of episodes) {
    const status = overviewStatus(episode, qualities);
    counts.set(status, (counts.get(status) ?? 0) + 1);
  }
  return (
    <div className="episode-status-filters" aria-label="Filter episode status">
      {overviewCategories.map((status) => (
        <label key={status} className={`episode-state-${status.toLowerCase()}`}>
          <input
            type="checkbox"
            checked={!hidden.includes(status)}
            onChange={(event) =>
              setHidden(
                event.target.checked
                  ? hidden.filter((value) => value !== status)
                  : [...hidden, status],
              )
            }
          />
          {status}: <strong>{counts.get(status) ?? 0}</strong>
        </label>
      ))}
    </div>
  );
}
