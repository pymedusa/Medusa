import { AppLink } from "../../components/AppLink";
import { webRoot } from "../../lib/api";
import type { Row } from "../activity/data";
export type BacklogAction = { show: string; episode?: string; archive?: boolean };
export function BacklogEpisodeActions({
  show,
  episode,
  pending,
  onAction,
}: {
  show: string;
  episode: Row;
  pending: boolean;
  onAction: (action: BacklogAction) => void;
}) {
  const params = new URLSearchParams({
    showslug: show,
    season: String(episode.season),
    episode: String(episode.episode),
    manual_search_type: "episode",
  });
  return (
    <div className="toolbar">
      <button
        className="plain-button"
        type="button"
        disabled={pending}
        aria-label={`Search ${episode.slug}`}
        title="Forced Search"
        onClick={() => onAction({ show, episode: String(episode.slug) })}
      >
        <img src={`${webRoot}/images/search16.png`} alt="Automatic search" width={16} height={16} />
      </button>
      <AppLink
        href={`/home/snatchSelection?${params}`}
        aria-label={`Manual search ${episode.slug}`}
      >
        <img
          src={`${webRoot}/images/manualsearch.png`}
          alt="Manual search"
          width={16}
          height={16}
        />
      </AppLink>
      {episode.statusString === "Downloaded" && (
        <button
          className="button secondary"
          type="button"
          disabled={pending}
          onClick={() => onAction({ show, episode: String(episode.slug), archive: true })}
        >
          Archive episode
        </button>
      )}
    </div>
  );
}
