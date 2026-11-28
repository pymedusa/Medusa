import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { FailedSearchDialog } from "./FailedSearchDialog";
import { AppLink } from "../../components/AppLink";
import { webRoot } from "../../lib/api";
import { errorText, showPath, type Episode } from "./library-data";
import { useEpisodeOperations } from "./useEpisodeOperations";
export function EpisodeSearchActions({ slug, episode }: { slug: string; episode: Episode }) {
  const search = useEpisodeOperations(slug);
  const [confirmRetry, setConfirmRetry] = useState(false);
  const retryStatus = ["Downloaded", "Snatched", "Snatched (Proper)", "Snatched (Best)"].includes(
    episode.status,
  );
  const settings = useQuery({
    queryKey: ["search-config"],
    queryFn: () => api<{ general?: { failedDownloads?: { enabled?: boolean } } }>("config/search"),
    enabled: retryStatus,
  });
  const retry = retryStatus && settings.data?.general?.failedDownloads?.enabled;
  const queue = (failed: boolean) => {
    setConfirmRetry(false);
    search.mutate({ action: failed ? "failed" : "search", episodes: [episode.slug] });
  };
  return (
    <span className="episode-search-actions">
      <button
        type="button"
        className="plain-button"
        disabled={
          search.isPending ||
          episode.status === "Unaired" ||
          (retryStatus && (settings.isPending || settings.isError))
        }
        aria-label={`Search ${episode.slug}`}
        title={retry ? "Retry Download" : "Forced Search"}
        onClick={() => (retry ? setConfirmRetry(true) : queue(false))}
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
      {confirmRetry && (
        <FailedSearchDialog
          episode={episode.slug}
          onSearch={queue}
          onClose={() => setConfirmRetry(false)}
        />
      )}
      {settings.error && <span role="alert">{errorText(settings.error)}</span>}
      {search.error && <span role="alert">{errorText(search.error)}</span>}
      {search.isSuccess && <output>Search queued.</output>}
    </span>
  );
}
