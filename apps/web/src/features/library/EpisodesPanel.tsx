import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { RowSelectionState } from "@tanstack/react-table";
import { api } from "../../lib/api";
import { queryKeys } from "../../lib/query-keys";
import { getEpisodes, errorText } from "./library-data";
import { useShowSpecials } from "./use-show-specials";
import { EpisodeTable } from "./EpisodeTable";
import { EpisodeStatusFilters } from "./EpisodeStatusFilters";
import { EpisodeBulkActions } from "./EpisodeBulkActions";
import { overviewStatus, type QualityProfile } from "./episode-table-features";
import "./episode-table.css";
import type { SeasonJump } from "./useSeasonJump";
import type { EpisodeDateFormat } from "./episode-air-date";
export function EpisodesPanel({
  slug,
  scene,
  anime,
  subtitles,
  qualities,
  seasonJump,
}: {
  slug: string;
  scene?: boolean;
  anime?: boolean;
  subtitles?: boolean;
  qualities?: QualityProfile;
  seasonJump?: SeasonJump | null;
}) {
  const { showSpecials } = useShowSpecials();
  const episodes = useQuery({
    queryKey: queryKeys.episodes({ slug }),
    queryFn: () => getEpisodes(slug),
  });
  const constants = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities: { values: { value: number; name: string; key: string }[] } }>(
        "config/consts",
      ),
  });
  const layout = useQuery({
    queryKey: ["library-layout"],
    queryFn: () =>
      api<EpisodeDateFormat & { show?: { pagination?: { enable?: boolean } } }>("config/layout"),
  });
  const qualityNames = useMemo(
    () =>
      new Map(
        constants.data?.qualities?.values.map((quality) => [quality.value, quality.name]) ?? [],
      ),
    [constants.data],
  );
  const qualityKeys = useMemo(
    () =>
      new Map(
        constants.data?.qualities?.values.map((quality) => [quality.value, quality.key]) ?? [],
      ),
    [constants.data],
  );
  const [selection, setSelection] = useState<RowSelectionState>({});
  const [hidden, setHidden] = useState<string[]>([]);
  const allEpisodes = episodes.data ?? [];
  const visible = useMemo(
    () =>
      (episodes.data ?? []).filter(
        (episode) => !hidden.includes(overviewStatus(episode, qualities)),
      ),
    [episodes.data, hidden, qualities],
  );
  const regular = useMemo(() => visible.filter((episode) => episode.season !== 0), [visible]);
  const specials = useMemo(() => visible.filter((episode) => episode.season === 0), [visible]);
  const options = {
    slug,
    scene,
    anime,
    subtitles,
    qualities: qualityNames,
    qualityKeys,
    dateFormat: layout.data,
  };
  const selected = allEpisodes
    .filter((episode) => selection[episode.slug])
    .map((episode) => episode.slug);
  return (
    <section className="show-episode-tables">
      <div className="episode-controls">
        <EpisodeStatusFilters
          episodes={allEpisodes.filter((episode) => episode.season !== 0)}
          hidden={hidden}
          setHidden={setHidden}
          qualities={qualities}
        />
        <EpisodeBulkActions
          slug={slug}
          selected={selected}
          clear={() => setSelection({})}
          qualities={qualityNames}
        />
      </div>
      {episodes.isPending && <output>Loading episodes…</output>}
      {episodes.error && (
        <p className="error" role="alert">
          {errorText(episodes.error)}
        </p>
      )}
      {!episodes.isPending && (
        <EpisodeTable
          data={regular}
          seasonJump={seasonJump}
          options={options}
          selection={selection}
          setSelection={setSelection}
          qualities={qualities}
          paginate={layout.data?.show?.pagination?.enable ?? true}
        />
      )}
      {showSpecials && allEpisodes.some((episode) => episode.season === 0) && (
        <EpisodeTable
          data={specials}
          seasonJump={seasonJump}
          options={options}
          selection={selection}
          setSelection={setSelection}
          qualities={qualities}
          specials
        />
      )}
    </section>
  );
}
