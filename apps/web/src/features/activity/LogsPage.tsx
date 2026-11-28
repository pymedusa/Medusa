import { RawLogButton } from "./RawLogButton";
import { logThreads } from "./log-threads";
import { DisplayDate } from "../../components/DisplayDate";
import { queryKeys } from "../../lib/query-keys";
import { logQuery, updateLogQuery } from "./log-query";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { DataTable } from "./DataTable";
import { message, rows } from "./data";
import type { Row } from "./data";
const columns = [
  {
    key: "timestamp",
    label: "Time",
    render: (row: Row) => <DisplayDate value={row.timestamp ?? row.datetime} seconds absolute />,
  },
  { key: "level", label: "Level" },
  { key: "thread", label: "Thread" },
  { key: "message", label: "Message" },
];
export function LogsPage() {
  const [level, setLevel] = useState(() => logQuery("minLevel", "INFO"));
  const [period, setPeriod] = useState(() => logQuery("periodFilter", "one_day"));
  const [search, setSearch] = useState(() => logQuery("searchQuery", ""));
  const [thread, setThread] = useState(() => logQuery("threadFilter", ""));
  const [live, setLive] = useState(false);
  const query = useQuery({
    queryKey: queryKeys.logs({ level, period, search, thread }),
    queryFn: () =>
      api<unknown>(
        `log?${new URLSearchParams({ level, period, thread, query: search, limit: "1000" })}`,
      ),
    refetchInterval: live ? 3000 : false,
  });
  return (
    <section>
      <div className="page-heading">
        <h1>Logs</h1>
        <p className="muted">Filter application events and investigate errors.</p>
      </div>
      <div className="toolbar">
        <label className="field">
          Minimum level
          <select
            value={level}
            onChange={(event) => {
              setLevel(event.target.value);
              updateLogQuery("minLevel", event.target.value);
            }}
          >
            {["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"].map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label className="field">
          Period
          <select
            value={period}
            onChange={(event) => {
              setPeriod(event.target.value);
              updateLogQuery("periodFilter", event.target.value);
            }}
          >
            <option value="all">All available</option>
            <option value="one_day">Last day</option>
            <option value="one_week">Last week</option>
            <option value="three_days">Last 3 days</option>
          </select>
        </label>
        <label className="field">
          Message search
          <input
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              updateLogQuery("searchQuery", event.target.value);
            }}
          />
        </label>
        <label className="field">
          Thread
          <select
            value={thread}
            onChange={(event) => {
              setThread(event.target.value);
              updateLogQuery("threadFilter", event.target.value);
            }}
          >
            {logThreads.map((value) => (
              <option key={value} value={value}>
                {value || "All threads"}
              </option>
            ))}
          </select>
        </label>
        <RawLogButton
          query={new URLSearchParams({
            level,
            period,
            thread,
            query: search,
            limit: "1000",
          }).toString()}
        />
        <label>
          <input
            type="checkbox"
            checked={live}
            onChange={(event) => setLive(event.target.checked)}
          />{" "}
          Update live
        </label>
        <button type="button" className="button secondary" onClick={() => void query.refetch()}>
          Refresh
        </button>
      </div>
      {query.isPending && <output>Loading logs…</output>}
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
      {query.data !== undefined && (
        <DataTable
          data={rows(query.data)}
          fields={columns}
          caption="Log entries"
          pagination={false}
          filter={false}
        />
      )}
    </section>
  );
}
