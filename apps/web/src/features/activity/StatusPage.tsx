import { DisplayDate } from "../../components/DisplayDate";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { DataTable } from "./DataTable";
import { message, record, rows, text } from "./data";
import type { Row } from "./data";
const schedulerFields = [
  { key: "name", label: "Scheduler" },
  { key: "isAlive", label: "Running" },
  { key: "isEnabled", label: "Enabled" },
  { key: "isActive", label: "Busy" },
  { key: "lastRun", label: "Last run", render: (row: Row) => <DisplayDate value={row.lastRun} /> },
  {
    key: "nextRun",
    label: "Next run",
    render: (row: Row) =>
      typeof row.nextRun === "number" ? `${Math.ceil(row.nextRun / 60000)} min` : text(row.nextRun),
  },
];
const queueFields = [
  { key: "showSlug", label: "Show" },
  { key: "name", label: "Task" },
  { key: "inProgress", label: "In progress" },
  { key: "priority", label: "Priority" },
  { key: "added", label: "Added", render: (row: Row) => <DisplayDate value={row.added} /> },
];
const processFields = [
  { key: "name", label: "Task" },
  { key: "config.path", label: "Path" },
  { key: "inProgress", label: "In progress" },
  {
    key: "startTime",
    label: "Started",
    render: (row: Row) => <DisplayDate value={row.startTime} />,
  },
];
const systemFields = [
  { key: "branch", label: "branch" },
  { key: "pythonVersion", label: "pythonVersion" },
  { key: "os", label: "os" },
  { key: "timezone", label: "timezone" },
  { key: "memoryUsage", label: "Backend RAM (current)" },
  { key: "memoryPeak", label: "Backend RAM (peak since startup)" },
  { key: "pid", label: "pid" },
];
const diskFields = [
  { key: "location", label: "Location" },
  { key: "freeSpace", label: "Free space" },
];
export function StatusPage() {
  const query = useQuery({
    queryKey: ["system-status"],
    queryFn: () => api<Row>("config/system"),
    refetchInterval: 10000,
  });
  return (
    <section className="space-y-6">
      <div className="page-heading">
        <h1>Status</h1>
        <p className="muted">Live schedulers, processing queues, and storage.</p>
        <button type="button" className="button secondary" onClick={() => void query.refetch()}>
          Refresh
        </button>
      </div>
      {query.isPending && <output>Loading system status…</output>}
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
      {query.data && (
        <>
          <div className="panel">
            <dl className="grid gap-4 sm:grid-cols-3">
              {systemFields.map(({ key, label }) => (
                <div key={key}>
                  <dt className="muted">{label}</dt>
                  <dd>{text(query.data[key]) || "Unavailable"}</dd>
                </div>
              ))}
            </dl>
          </div>
          <h2>Schedulers</h2>
          <DataTable
            pagination={false}
            filter={false}
            data={rows(query.data.schedulers)}
            fields={schedulerFields}
            caption="Schedulers"
          />
          <h2>Show queue</h2>
          <DataTable
            pagination={false}
            filter={false}
            data={rows(query.data.showQueue)}
            fields={queueFields}
            caption="Queued show tasks"
          />
          <h2>Post-processing queue</h2>
          <DataTable
            pagination={false}
            filter={false}
            data={rows(query.data.postProcessQueue)}
            fields={processFields}
            caption="Post-processing tasks"
          />
          <h2>Disk space</h2>
          <DataTable
            pagination={false}
            filter={false}
            data={[
              record(record(query.data.diskSpace).tvDownloadDir),
              ...rows(record(query.data.diskSpace).rootDir),
            ]}
            fields={diskFields}
            caption="Storage locations"
          />
        </>
      )}
    </section>
  );
}
