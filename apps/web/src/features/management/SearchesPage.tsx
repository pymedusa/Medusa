import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { DataTable } from "../activity/DataTable";
import { jsonBody, message, rows, text } from "../activity/data";
import type { Row } from "../activity/data";
const fields = [
  { key: "name", label: "Scheduler" },
  { key: "isEnabled", label: "Enabled" },
  { key: "isActive", label: "Searching" },
  { key: "nextRun", label: "Next run in milliseconds" },
];
const actions = [
  { label: "Daily search", path: "search/daily", method: "PUT" },
  { label: "Backlog search", path: "search/backlog", method: "PUT" },
  { label: "Proper search", path: "search/proper", method: "PUT" },
  { label: "Subtitle search", path: "search/subtitles", method: "PUT" },
  {
    label: "Check download clients",
    path: "system/operation",
    method: "POST",
    body: { type: "FORCEADH" },
  },
  {
    label: "Refresh scene aliases",
    path: "alias-source/all/operation",
    method: "POST",
    body: { type: "REFRESH" },
  },
];
export function SearchesPage() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["system-status"],
    queryFn: () => api<Row>("config/system"),
    refetchInterval: 10000,
  });
  const mutation = useMutation({
    mutationFn: (action: { path: string; method: string; body?: unknown }) =>
      api<unknown>(action.path, {
        ...(action.body ? jsonBody(action.body) : {}),
        method: action.method,
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["system-status"] });
    },
  });
  const schedulers = rows(query.data?.schedulers);
  const backlog = schedulers.find((item) => item.key === "backlog");
  return (
    <section>
      <div className="page-heading">
        <h1>Searches and schedulers</h1>
        <p className="muted">Start scheduled tasks immediately and control backlog searching.</p>
      </div>
      <div className="panel">
        <div className="toolbar">
          {actions.map((action) => (
            <button
              type="button"
              className="button secondary"
              key={action.path}
              disabled={mutation.isPending}
              onClick={() => mutation.mutate(action)}
            >
              {action.label}
            </button>
          ))}
          <button
            type="button"
            className="button secondary"
            disabled={mutation.isPending}
            onClick={() =>
              mutation.mutate({
                path: "search/backlog",
                method: "PUT",
                body: { options: { paused: backlog?.isEnabled !== "Paused" } },
              })
            }
          >
            {backlog?.isEnabled === "Paused" ? "Resume backlog" : "Pause backlog"}
          </button>
        </div>
      </div>
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {mutation.isSuccess && (
        <output className="success">
          {mutation.data ? text(mutation.data) : "Task submitted."}
        </output>
      )}
      <DataTable data={schedulers} fields={fields} caption="Search schedulers" />
    </section>
  );
}
