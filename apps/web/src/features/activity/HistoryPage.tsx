import { DisplayDate } from "../../components/DisplayDate";
import { useHistory } from "./useHistory";
import { HistoryEvents } from "./HistoryEvents";
import { DataTable } from "./DataTable";
import { message, rows, text } from "./data";
import type { Row } from "./data";
const columns = [
  {
    key: "actionDate",
    label: "Date",
    render: (row: Row) => <DisplayDate value={row.actionDate} seconds />,
  },
  { key: "episodeTitle", label: "Episode" },
  { key: "statusName", label: "Action" },
  { key: "clientStatus", label: "Download status" },
  { key: "resource", label: "Release" },
  { key: "provider.name", label: "Provider" },
];
const compactColumns = [
  columns[0],
  columns[1],
  {
    key: "events",
    label: "History",
    render: (row: Row) => <HistoryEvents events={rows(row.rows)} />,
  },
];
export function HistoryPage({ downloads = false }: { downloads?: boolean }) {
  const {
    page,
    limit,
    setPage,
    confirm,
    setConfirm,
    layout,
    setLayout,
    saveLayout,
    title,
    query,
    mutation,
    data,
  } = useHistory(downloads);
  return (
    <section>
      <div className="page-heading">
        <h1>{title}</h1>
        <p className="muted">
          {downloads
            ? "Snatched releases and their reported download-client status."
            : "Search, download, processing, and subtitle activity."}
        </p>
      </div>
      <div className="toolbar">
        {!downloads && (
          <label className="field">
            Layout
            <select
              value={layout}
              onChange={(event) => {
                setLayout(event.target.value);
                saveLayout.mutate(event.target.value);
              }}
            >
              <option value="detailed">Detailed</option>
              <option value="compact">Compact</option>
            </select>
          </label>
        )}
        <button type="button" className="button secondary" onClick={() => void query.refetch()}>
          Refresh
        </button>
        {!downloads && (
          <>
            <button type="button" className="button secondary" onClick={() => setConfirm("trim")}>
              Trim old history
            </button>
            <button type="button" className="button secondary" onClick={() => setConfirm("clear")}>
              Clear history
            </button>
          </>
        )}
      </div>
      {confirm && (
        <div className="panel">
          <p>
            {confirm === "clear"
              ? "Delete every history record? Media files will be kept."
              : "Delete history older than 30 days?"}
          </p>
          <button
            type="button"
            className="button"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate(confirm)}
          >
            Confirm {confirm}
          </button>
          <button type="button" className="button secondary" onClick={() => setConfirm("")}>
            Cancel
          </button>
        </div>
      )}
      {query.isPending && <output>Loading {title.toLowerCase()}…</output>}
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {query.data !== undefined && (
        <DataTable
          data={data}
          fields={layout === "compact" ? compactColumns : columns}
          caption={title}
        />
      )}
      <div className="toolbar">
        <button
          type="button"
          className="button secondary"
          disabled={page === 1}
          onClick={() => setPage(page - 1)}
        >
          Previous {limit}
        </button>
        <span>Batch {text(page)}</span>
        <button
          type="button"
          className="button secondary"
          disabled={rows(query.data).length < limit}
          onClick={() => setPage(page + 1)}
        >
          Next {limit}
        </button>
      </div>
    </section>
  );
}
