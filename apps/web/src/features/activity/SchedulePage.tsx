import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { DataTable } from "./DataTable";
import { date, message, rows, text } from "./data";
import type { Row } from "./data";
const categories = ["missed", "today", "soon", "later"];
const columns = [
  { key: "showName", label: "Show" },
  { key: "episodeSlug", label: "Episode" },
  { key: "epName", label: "Title" },
  { key: "localAirTime", label: "Airs", render: (row: Row) => date(row.localAirTime) },
  { key: "network", label: "Network" },
];
export function SchedulePage() {
  const [category, setCategory] = useState("today");
  const [paused, setPaused] = useState(false);
  const query = useQuery({
    queryKey: ["schedule", category, paused],
    queryFn: () =>
      api<Record<string, unknown>>(`schedule?category[]=${category}${paused ? "&paused=1" : ""}`),
  });
  const data = Object.values(query.data ?? {}).flatMap(rows);
  return (
    <section>
      <div className="page-heading">
        <h1>Episode schedule</h1>
        <p className="muted">Upcoming broadcasts and episodes you missed.</p>
      </div>
      <div className="toolbar">
        <label className="field">
          Show episodes
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            {categories.map((value) => (
              <option key={value} value={value}>
                {value.charAt(0).toUpperCase() + value.slice(1)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={paused}
            onChange={(event) => setPaused(event.target.checked)}
          />{" "}
          Include paused shows
        </label>
        <button className="button secondary" type="button" onClick={() => void query.refetch()}>
          Refresh
        </button>
      </div>
      {query.isPending && <p role="status">Loading schedule…</p>}
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
      {query.data && (
        <DataTable data={data} fields={columns} caption={`${text(category)} episodes`} />
      )}
    </section>
  );
}
