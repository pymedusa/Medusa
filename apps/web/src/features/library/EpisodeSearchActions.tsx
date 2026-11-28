import { AppLink } from "../../components/AppLink";
import { webRoot } from "../../lib/api";
import { errorText, showPath, type Episode } from "./library-data";
import { useEpisodeOperations } from "./useEpisodeOperations";
export function EpisodeSearchActions({ slug, episode }: { slug: string; episode: Episode }) {
  const search = useEpisodeOperations(slug);
  return (
    <span className="episode-search-actions">
      <button
        type="button"
        className="plain-button"
        disabled={search.isPending || episode.status === "Unaired"}
        aria-label={`Search ${episode.slug}`}
        onClick={() => search.mutate({ action: "search", episodes: [episode.slug] })}
      >
        <img src={`${webRoot}/images/search16.png`} alt="Automatic search" width={16} height={16} />
      </button>
      <AppLink
        href={showPath(slug, "snatchSelection", {
          season: String(episode.season),
          episode: String(episode.episode),
          manual_search_type: "episode",
        })}
        aria-label={`Manual search ${episode.slug}`}
      >
        <img
          src={`${webRoot}/images/manualsearch.png`}
          alt="Manual search"
          width={16}
          height={16}
        />
      </AppLink>
      {search.error && <span role="alert">{errorText(search.error)}</span>}
      {search.isSuccess && <output>Search queued.</output>}
    </span>
  );
}
