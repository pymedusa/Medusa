import { queryKeys } from "../../lib/query-keys";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { RowSelectionState } from "@tanstack/react-table";
import { api } from "../../lib/api";
import { jsonBody, record, rows } from "../activity/data";
import type { Row } from "../activity/data";
export function useManagedEpisodes(subtitles: boolean) {
  const client = useQueryClient();
  const [filter, setFilter] = useState(() =>
    subtitles ? "all" : (new URLSearchParams(window.location.search).get("status") ?? "3"),
  );
  const [target, setTarget] = useState("5");
  const [selection, setSelection] = useState<RowSelectionState>({});
  const query = useQuery({
    queryKey: queryKeys.managedEpisodes({ subtitles, filter }),
    queryFn: () =>
      api<Row>(
        subtitles
          ? `internal/getSubtitleMissed?language=${encodeURIComponent(filter)}`
          : `internal/getEpisodeStatus?status=${filter}`,
      ),
  });
  const languages = useQuery({
    queryKey: ["subtitle-settings"],
    queryFn: () => api<Row>("config/subtitles"),
    enabled: subtitles,
  });
  const grouped = subtitles ? query.data : record(query.data?.episodeStatus);
  const data: Row[] = Object.entries(grouped ?? {}).flatMap(([showSlug, value]) =>
    rows(record(value).episodes).map((episode) => ({
      ...episode,
      showSlug,
      showName: record(value).name,
      key: `${showSlug}:${String(episode.slug)}`,
    })),
  );
  const chosen = data.filter((row) => selection[String(row.key)]);
  const mutation = useMutation({
    mutationFn: () => {
      const shows = [...new Set(chosen.map((row) => row.showSlug))].map((showSlug) => ({
        slug: showSlug,
        episodes: chosen.filter((row) => row.showSlug === showSlug).map((row) => row.slug),
      }));
      return api<Row>(
        subtitles ? "internal/searchMissingSubtitles" : "internal/updateEpisodeStatus",
        jsonBody(subtitles ? { language: filter, shows } : { status: Number(target), shows }),
      );
    },
    onSuccess: () => {
      setSelection({});
      void client.invalidateQueries({ queryKey: ["managed-episodes"] });
    },
  });
  return {
    query,
    languages,
    filter,
    setFilter,
    target,
    setTarget,
    selection,
    setSelection,
    data,
    chosen,
    mutation,
  };
}
