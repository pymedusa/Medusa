import { queryKeys } from "../../lib/query-keys";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouterState } from "@tanstack/react-router";
import { api } from "../../lib/api";
import { message } from "./data";
export function ErrorLogsPage() {
  const search = useRouterState({ select: (state) => state.location.searchStr });
  const level = new URLSearchParams(search).get("level") === "30" ? "WARNING" : "ERROR";
  const [autoUpdate, setAutoUpdate] = useState(true);
  const query = useQuery({
    queryKey: queryKeys.reportedLogs({ level }),
    queryFn: () => api<string[]>(`log/reporter?level=${level}`),
    refetchInterval: (result) => (autoUpdate && result.state.fetchFailureCount < 5 ? 1500 : false),
  });
  return (
    <section>
      <div className="page-heading">
        <h1>{level === "WARNING" ? "Warning Logs" : "Error Logs"}</h1>
      </div>
      <div className="toolbar">
        <button type="button" className="button" onClick={() => setAutoUpdate((value) => !value)}>
          {autoUpdate ? "Pause" : "Resume"}
        </button>
      </div>
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
      {query.isPending ? (
        <output>Loading events…</output>
      ) : (
        <pre>{query.data?.length ? query.data.join("\n") : "There are no events to display"}</pre>
      )}
    </section>
  );
}
