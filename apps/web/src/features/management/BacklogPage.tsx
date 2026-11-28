import { DisplayDate } from "../../components/DisplayDate";
import { queryKeys } from "../../lib/query-keys";
import { useBacklogPreferences } from "./useBacklogPreferences";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { DataTable } from "../activity/DataTable";
import { jsonBody, message, rows, text } from "../activity/data";
import type { Row } from "../activity/data";
export function BacklogPage() {
  const client = useQueryClient();
  const { period, status, layout, save } = useBacklogPreferences();
  const query = useQuery({
    queryKey: queryKeys.backlog({ period, status }),
    enabled: layout.isSuccess,
    queryFn: () => api<unknown>(`internal/getEpisodeBacklog?period=${period}&status=${status}`),
  });
  const mutation = useMutation({
    mutationFn: ({ show, episode }: { show: string; episode?: string }) =>
      episode
        ? api(`series/${show}/episodes`, {
            ...jsonBody({ [episode]: { status: 6 } }),
            method: "PATCH",
          })
        : api("search/backlog", { ...jsonBody({ showSlug: show }), method: "PUT" }),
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
  const fields = [
    { key: "showName", label: "Show" },
    { key: "slug", label: "Episode" },
    { key: "name", label: "Title" },
    { key: "statusString", label: "Status" },
    { key: "qualityString", label: "Quality" },
    { key: "airdate", label: "Aired", render: (row: Row) => <DisplayDate value={row.airdate} /> },
    {
      key: "actions",
      label: "Actions",
      render: (row: Row) => (
        <div className="toolbar">
          <button
            type="button"
            className="button secondary"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate({ show: String(row.showSlug) })}
          >
            Search show
          </button>
          <button
            type="button"
            className="button secondary"
            disabled={mutation.isPending}
            onClick={() =>
              mutation.mutate({ show: String(row.showSlug), episode: String(row.slug) })
            }
          >
            Archive episode
          </button>
        </div>
      ),
    },
  ];
  return (
    <section>
      <div className="page-heading">
        <h1>Backlog Overview</h1>
        <p className="muted">Wanted episodes and releases that can be upgraded.</p>
      </div>
      <div className="toolbar">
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
      <DataTable data={data} fields={fields} caption="Backlog episodes" />
    </section>
  );
}
