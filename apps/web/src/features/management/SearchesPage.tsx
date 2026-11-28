import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { jsonBody, message, record, rows, text } from "../activity/data";
import type { Row } from "../activity/data";
import { SearchTaskSection } from "./SearchTaskSection";
const tasks = [
  { key: "backlog", title: "Backlog Search", path: "search/backlog" },
  { key: "dailySearch", title: "Daily Search", path: "search/daily" },
  { key: "properFinder", title: "Propers Search", path: "search/proper" },
  { key: "subtitlesFinder", title: "Subtitle Search", path: "search/subtitles" },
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
        <h1>Manage Searches</h1>
      </div>
      {tasks.map((task) => (
        <SearchTaskSection
          key={task.key}
          title={task.title}
          scheduler={schedulers.find((item) => item.key === task.key)}
          disabled={mutation.isPending}
          onForce={() => mutation.mutate({ path: task.path, method: "PUT" })}
          onPause={
            task.key === "backlog"
              ? () =>
                  mutation.mutate({
                    path: "search/backlog",
                    method: "PUT",
                    body: { options: { paused: backlog?.isEnabled !== "Paused" } },
                  })
              : undefined
          }
          paused={task.key === "backlog" && backlog?.isEnabled === "Paused"}
        />
      ))}
      <SearchTaskSection
        title="Automatic Download Handler"
        scheduler={schedulers.find((item) => item.key === "downloadHandler")}
        disabled={mutation.isPending}
        onForce={() =>
          mutation.mutate({ path: "system/operation", method: "POST", body: { type: "FORCEADH" } })
        }
      />
      <section className="search-task-section">
        <h2>Scene Exceptions:</h2>
        <button
          type="button"
          className="button secondary"
          disabled={mutation.isPending}
          onClick={() =>
            mutation.mutate({
              path: "alias-source/all/operation",
              method: "POST",
              body: { type: "REFRESH" },
            })
          }
        >
          Refresh
        </button>
      </section>
      <section className="search-task-section">
        <h2>Recommended Shows:</h2>
        <div className="toolbar">
          {["trakt", "imdb", "anidb", "anilist"].map((source) => (
            <button
              type="button"
              className="button secondary"
              key={source}
              disabled={mutation.isPending}
              onClick={() => mutation.mutate({ path: `recommended/${source}`, method: "POST" })}
            >
              {source}
            </button>
          ))}
        </div>
      </section>
      <section className="search-task-section">
        <h2>Search Queue:</h2>
        <dl>
          {Object.entries({
            ...record(schedulers.find((item) => item.key === "searchQueue")?.queueLength),
            ...record(schedulers.find((item) => item.key === "forcedSearchQueue")?.queueLength),
          }).map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{text(value)} pending items</dd>
            </div>
          ))}
        </dl>
      </section>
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
    </section>
  );
}
