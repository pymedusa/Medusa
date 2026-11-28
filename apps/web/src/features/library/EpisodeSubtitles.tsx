import { useMemo } from "react";
import { RecordTable } from "../../components/RecordTable";
import { useRecordTable, type RecordColumn } from "../../components/use-record-table";
import { queryKeys } from "../../lib/query-keys";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { webRequest } from "../../lib/api";
import { errorText, type Episode } from "./library-data";

interface Subtitle {
  id: string;
  filename: string;
  lang: string;
  provider: string;
  score: number;
  sub_score: number;
  missing_guess?: string[];
}
interface SubtitleResponse {
  result: string;
  description?: string;
  subtitles?: Subtitle[];
}
interface SubtitleRow extends Subtitle {
  download: (id: string) => void;
  isPending: boolean;
}
const columns: RecordColumn<SubtitleRow>[] = [
  { accessorKey: "filename", header: "Filename" },
  { accessorKey: "lang", header: "Language" },
  { accessorKey: "provider", header: "Provider" },
  { accessorKey: "score", header: "Score" },
  {
    id: "missing",
    header: "Missing Matches",
    accessorFn: (subtitle) => subtitle.missing_guess?.join(", "),
  },
  {
    id: "download",
    header: "Download",
    cell: ({ row }) => (
      <button
        type="button"
        className="button secondary"
        disabled={row.original.isPending}
        onClick={() => row.original.download(row.original.id)}
      >
        Download subtitle
      </button>
    ),
  },
];

const rowId = (subtitle: Subtitle) => `${subtitle.provider}-${subtitle.id}`;
export function EpisodeSubtitles({ slug, episode }: { slug: string; episode: Episode }) {
  const client = useQueryClient();
  const parameters = {
    showslug: slug,
    season: String(episode.season),
    episode: String(episode.episode),
  };
  const request = async (path: string, extra: Record<string, string> = {}) => {
    const result = await webRequest<SubtitleResponse>(
      `${path}?${new URLSearchParams({ ...parameters, ...extra })}`,
    );
    if (result.result === "failure")
      throw new Error(result.description ?? "Subtitle search failed");
    return result;
  };
  const search = useQuery({
    queryKey: queryKeys.subtitleSearch({ slug, episodeSlug: episode.slug }),
    queryFn: () => request("home/manualSearchSubtitles"),
    enabled: false,
  });
  const download = useMutation({
    mutationFn: (id?: string) =>
      id
        ? request("home/manualSearchSubtitles", { picked_id: id })
        : request("home/searchEpisodeSubtitles"),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.episodes({ slug }) }),
  });
  const { mutate, isPending } = download;
  const data = useMemo(
    () =>
      (search.data?.subtitles ?? []).map((subtitle) => ({
        ...subtitle,
        download: mutate,
        isPending,
      })),
    [search.data?.subtitles, mutate, isPending],
  );
  const table = useRecordTable({
    data,
    columns,
    getRowId: rowId,
  });
  return (
    <div className="episode-subtitles">
      <h3>Subtitles</h3>
      <div className="toolbar">
        <button
          type="button"
          className="button secondary"
          disabled={search.isFetching || download.isPending}
          onClick={() => void search.refetch()}
        >
          Manual subtitle search
        </button>
        <button
          type="button"
          className="button secondary"
          disabled={search.isFetching || download.isPending}
          onClick={() => download.mutate(undefined)}
        >
          Automatic subtitle download
        </button>
      </div>
      {(search.isFetching || download.isPending) && <output>Searching subtitle providers…</output>}
      {(search.error || download.error) && (
        <p className="error" role="alert">
          {errorText(search.error || download.error)}
        </p>
      )}
      {download.isSuccess && <output>Subtitle download completed.</output>}
      {search.data?.subtitles && (
        <div className="table-scroll">
          <RecordTable table={table} caption="Subtitle search results" />
        </div>
      )}
    </div>
  );
}
