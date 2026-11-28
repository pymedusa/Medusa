import { queryKeys } from "../../lib/query-keys";
import { useShowSpecials } from "./use-show-specials";
import { EpisodeSubtitles } from "./EpisodeSubtitles";
import { SceneNumberingForm } from "./SceneNumberingForm";
import { AppLink } from "../../components/AppLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { errorText, getEpisodes, json, showPath } from "./library-data";

export function EpisodesPanel({
  slug,
  scene,
  anime,
  subtitles,
}: {
  slug: string;
  scene?: boolean;
  anime?: boolean;
  subtitles?: boolean;
}) {
  const { showSpecials } = useShowSpecials();
  const client = useQueryClient();
  const episodes = useQuery({
    queryKey: queryKeys.episodes({ slug }),
    queryFn: () => getEpisodes(slug),
  });
  const [season, setSeason] = useState("all");
  const [selected, setSelected] = useState<string[]>([]);
  const [status, setStatus] = useState("wanted");
  const mutation = useMutation({
    mutationFn: ({ action }: { action: "status" | "search" | "delete" }) => {
      if (action === "search")
        return api("search/backlog", json("PUT", { showSlug: slug, episodes: selected }));
      if (action === "delete")
        return Promise.all(
          selected.map((episode) =>
            api(`series/${slug}/episodes/${episode}`, { method: "DELETE" }),
          ),
        );
      return api(
        `series/${slug}/episodes`,
        json(
          "PATCH",
          Object.fromEntries(
            selected.map((episode) => [
              episode,
              {
                status: { wanted: 3, skipped: 5, ignored: 7, archived: 6, downloaded: 4 }[
                  status as "wanted" | "skipped" | "ignored" | "archived" | "downloaded"
                ],
              },
            ]),
          ),
        ),
      );
    },
    onSuccess: async () => {
      setSelected([]);
      await client.invalidateQueries({ queryKey: queryKeys.episodes({ slug }) });
    },
  });
  const visible = (episodes.data ?? []).filter(
    (episode) =>
      (showSpecials || episode.season !== 0) &&
      (season === "all" || episode.season === Number(season)),
  );
  const seasons = [...new Set(episodes.data?.map((episode) => episode.season))].sort(
    (a, b) => b - a,
  );
  return (
    <section className="panel">
      <div className="page-heading">
        <h2>Episodes</h2>
        <AppLink
          href={showPath(slug, "snatchSelection", { season: "1", manual_search_type: "season" })}
        >
          Manual search
        </AppLink>
      </div>
      <div className="toolbar">
        <label className="field">
          Season
          <select value={season} onChange={(event) => setSeason(event.target.value)}>
            <option value="all">All seasons</option>
            {seasons.map((value) => (
              <option key={value} value={value}>
                {value === 0 ? "Specials" : `Season ${value}`}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Set selected status
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            {["wanted", "skipped", "ignored", "archived", "downloaded"].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <button
          className="button"
          type="button"
          disabled={!selected.length || mutation.isPending}
          onClick={() => mutation.mutate({ action: "status" })}
        >
          Apply status
        </button>
        <button
          className="button secondary"
          type="button"
          disabled={!selected.length || mutation.isPending}
          onClick={() => mutation.mutate({ action: "search" })}
        >
          Search selected
        </button>
        <button
          className="button secondary"
          type="button"
          disabled={!selected.length || mutation.isPending}
          onClick={() => {
            if (
              window.confirm(
                `Remove ${selected.length} selected episodes from the database? Files will stay on disk.`,
              )
            )
              mutation.mutate({ action: "delete" });
          }}
        >
          Remove episode records
        </button>
      </div>
      {episodes.isPending && <output>Loading episodes…</output>}
      {episodes.error && (
        <p className="error" role="alert">
          {errorText(episodes.error)}
        </p>
      )}
      {mutation.error && (
        <p className="error" role="alert">
          {errorText(mutation.error)}
        </p>
      )}
      {mutation.isSuccess && <output className="success">Episode operation completed.</output>}
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>
                <input
                  aria-label="Select visible episodes"
                  type="checkbox"
                  checked={
                    visible.length > 0 &&
                    visible.every((episode) => selected.includes(episode.slug))
                  }
                  onChange={(event) =>
                    setSelected(event.target.checked ? visible.map((episode) => episode.slug) : [])
                  }
                />
              </th>
              <th>Episode</th>
              <th>Title</th>
              <th>Air date</th>
              <th>Status</th>
              <th>Quality</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((episode, index) => (
              <tr
                key={episode.slug}
                id={
                  visible.findIndex((item) => item.season === episode.season) === index
                    ? `season-${episode.season}`
                    : undefined
                }
              >
                <td>
                  <input
                    aria-label={`Select ${episode.slug} ${episode.title}`}
                    type="checkbox"
                    checked={selected.includes(episode.slug)}
                    onChange={(event) =>
                      setSelected((values) =>
                        event.target.checked
                          ? [...values, episode.slug]
                          : values.filter((value) => value !== episode.slug),
                      )
                    }
                  />
                </td>
                <td>{episode.slug}</td>
                <td>
                  <details>
                    <summary>{episode.title || "Untitled episode"}</summary>
                    <p>{episode.description || "No description available."}</p>
                    {episode.file?.location && <p className="muted">{episode.file.location}</p>}
                    <AppLink
                      href={showPath(slug, "snatchSelection", {
                        season: String(episode.season),
                        episode: String(episode.episode),
                        manual_search_type: "episode",
                      })}
                    >
                      Search releases
                    </AppLink>
                    {scene && <SceneNumberingForm slug={slug} episode={episode} anime={anime} />}
                    {subtitles && episode.file?.location && (
                      <EpisodeSubtitles slug={slug} episode={episode} />
                    )}
                  </details>
                </td>
                <td>{episode.airDate ?? "Unknown"}</td>
                <td>{episode.status}</td>
                <td>{episode.quality ?? "Unknown"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!episodes.isPending && !visible.length && (
        <p className="muted">No episodes in this season.</p>
      )}
    </section>
  );
}
