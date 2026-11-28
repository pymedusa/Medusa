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
          <table>
            <thead>
              <tr>
                <th>Filename</th>
                <th>Language</th>
                <th>Provider</th>
                <th>Score</th>
                <th>Missing Matches</th>
                <th>Download</th>
              </tr>
            </thead>
            <tbody>
              {search.data.subtitles.map((subtitle) => (
                <tr key={`${subtitle.provider}-${subtitle.id}`}>
                  <td>{subtitle.filename}</td>
                  <td>{subtitle.lang}</td>
                  <td>{subtitle.provider}</td>
                  <td>{subtitle.score}</td>
                  <td>{subtitle.missing_guess?.join(", ")}</td>
                  <td>
                    <button
                      type="button"
                      className="button secondary"
                      disabled={download.isPending}
                      onClick={() => download.mutate(subtitle.id)}
                    >
                      Download subtitle
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
