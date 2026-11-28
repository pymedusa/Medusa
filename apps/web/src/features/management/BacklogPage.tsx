import { BacklogShow } from "./BacklogShow";
import { queryKeys } from "../../lib/query-keys";
import { useBacklogPreferences } from "./useBacklogPreferences";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { jsonBody, message, rows, text } from "../activity/data";
export function BacklogPage() {
  const client = useQueryClient();
  const { period, status, layout, save } = useBacklogPreferences();
  const query = useQuery({
    queryKey: queryKeys.backlog({ period, status }),
    enabled: layout.isSuccess,
    queryFn: () => api<unknown>(`internal/getEpisodeBacklog?period=${period}&status=${status}`),
  });
  const mutation = useMutation({
    mutationFn: ({
      show,
      episode,
      archive,
    }: {
      show: string;
      episode?: string;
      archive?: boolean;
    }) =>
      archive && episode
        ? api(`series/${show}/episodes`, {
            ...jsonBody({ [episode]: { status: 6 } }),
            method: "PATCH",
          })
        : api("search/backlog", {
            ...jsonBody({ showSlug: show, ...(episode ? { episodes: [episode] } : {}) }),
            method: "PUT",
          }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["backlog"] });
    },
  });
  const data = rows(query.data).flatMap((show) =>
    rows(show.episodes).map((episode) => ({
      ...episode,
      showName: show.name,
      showSlug: show.slug,
    })),
  );
  return (
    <section>
      <div className="page-heading">
        <h1>Backlog Overview</h1>
        <p className="muted">Wanted episodes and releases that can be upgraded.</p>
      </div>
      <div className="toolbar">
        <label className="field">
          Jump to Show
          <select
            defaultValue=""
            onChange={(event) =>
              document
                .getElementById(`show-${event.target.value}`)
                ?.scrollIntoView({ block: "start" })
            }
          >
            <option value="" disabled>
              --select show--
            </option>
            {rows(query.data).map((show) => (
              <option key={String(show.slug)} value={String(show.slug)}>
                {text(show.name)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Aired within
          <select
            value={period}
            disabled={save.isPending}
            onChange={(event) => save.mutate({ period: event.target.value, status })}
          >
            {[
              ["all", "All time"],
              ["one_day", "24 hours"],
              ["three_days", "3 days"],
              ["one_week", "7 days"],
              ["one_month", "30 days"],
            ].map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Status
          <select
            value={status}
            disabled={save.isPending}
            onChange={(event) => save.mutate({ period, status: event.target.value })}
          >
            <option value="all">All</option>
            <option value="wanted">Wanted</option>
            <option value="quality">Quality upgrade</option>
          </select>
        </label>
      </div>
      {query.isPending && <output>Loading backlog…</output>}
      {(query.error || mutation.error || layout.error || save.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error ?? layout.error ?? save.error)}
        </p>
      )}
      {mutation.isSuccess && (
        <output className="success">
          {typeof mutation.data === "string" ? mutation.data : "Operation completed."}
        </output>
      )}
      <p className="muted">
        {text(data.length)} episodes in {rows(query.data).length} shows
      </p>
      {rows(query.data).map((show) => (
        <BacklogShow
          key={String(show.slug)}
          show={show}
          pending={mutation.isPending}
          onAction={mutation.mutate}
        />
      ))}
    </section>
  );
}
