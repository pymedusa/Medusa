import { queryKeys } from "../../lib/query-keys";
import { useQuery } from "@tanstack/react-query";
import { getEpisodes, errorText } from "./library-data";
import { useShowSpecials } from "./use-show-specials";
export function SeasonNavigation({
  slug,
  onJump,
}: {
  slug: string;
  onJump?: (season: number) => void;
}) {
  const episodes = useQuery({
    queryKey: queryKeys.episodes({ slug }),
    queryFn: () => getEpisodes(slug),
  });
  const { showSpecials, toggle, error, pending } = useShowSpecials();
  const allSeasons = [...new Set(episodes.data?.map((episode) => episode.season))].sort(
    (a, b) => b - a,
  );
  const seasons = allSeasons.filter((season) => showSpecials || season !== 0);
  const jump = (season: string) => {
    if (onJump) onJump(Number(season));
    else document.getElementById(`season-${season}`)?.scrollIntoView({ behavior: "smooth" });
  };
  return (
    <div className="show-season-navigation">
      {allSeasons.includes(0) && (
        <span>
          Display Specials:{" "}
          <button type="button" className="plain-button" disabled={pending} onClick={toggle}>
            {showSpecials ? "Hide" : "Show"}
          </button>
        </span>
      )}
      {seasons.length >= 15 ? (
        <select
          aria-label="Jump to Season"
          defaultValue=""
          onChange={(event) => jump(event.target.value)}
        >
          <option value="">Jump to Season</option>
          {seasons.map((season) => (
            <option key={season} value={season}>
              {season === 0 ? "Specials" : season}
            </option>
          ))}
        </select>
      ) : (
        seasons.length > 0 && (
          <nav aria-label="Jump to season">
            Season:{" "}
            {seasons.map((season) => (
              <a
                key={season}
                href={`#season-${season}`}
                onClick={(event) => {
                  if (onJump) {
                    event.preventDefault();
                    jump(String(season));
                  }
                }}
              >
                {season === 0 ? "Specials" : season}
              </a>
            ))}
          </nav>
        )
      )}
      {error && <p role="alert">{errorText(error)}</p>}
    </div>
  );
}
