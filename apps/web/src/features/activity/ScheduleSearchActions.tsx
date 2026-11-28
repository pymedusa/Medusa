import { EpisodeSearchActions } from "../library/EpisodeSearchActions";
import type { Row } from "./data";
export function ScheduleSearchActions({ episode }: { episode: Row }) {
  const match = /s(\d+)e(\d+)/i.exec(String(episode.episodeSlug));
  return (
    <EpisodeSearchActions
      slug={String(episode.showSlug)}
      episode={{
        slug: String(episode.episodeSlug),
        season: Number(episode.season ?? match?.[1]),
        episode: Number(episode.episode ?? match?.[2]),
        title: String(episode.epName ?? ""),
        status: String(episode.statusString ?? "Wanted"),
      }}
    />
  );
}
