import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, webRequest } from "../../lib/api";
import { DataTable } from "./DataTable";
import { date, message, rows, text } from "./data";
import type { Row } from "./data";
const columns = [
  { key: "actionDate", label: "Date", render: (row: Row) => date(row.actionDate) },
  { key: "episodeTitle", label: "Episode" },
  { key: "statusName", label: "Action" },
  { key: "clientStatus", label: "Download status" },
  { key: "resource", label: "Release" },
  { key: "provider.name", label: "Provider" },
];
export function HistoryPage({ downloads = false }: { downloads?: boolean }) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [confirm, setConfirm] = useState("");
  const title = downloads ? "Downloads" : "History";
  const query = useQuery({
    queryKey: ["history", page, downloads],
    queryFn: () =>
      api<unknown>(
        `history?page=${page}&limit=100${downloads ? `&filter=${encodeURIComponent(JSON.stringify({ columnFilters: { statusName: 2 } }))}` : ""}`,
      ),
    refetchInterval: downloads ? 15000 : false,
  });
  const mutation = useMutation({
    mutationFn: (action: string) => webRequest(`history/${action}History`, { method: "POST" }),
    onSuccess: () => {
      setConfirm("");
      void client.invalidateQueries({ queryKey: ["history"] });
    },
  });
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
      {query.isPending && <p role="status">Loading {title.toLowerCase()}…</p>}
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {query.data !== undefined && (
        <DataTable data={rows(query.data)} fields={columns} caption={title} />
      )}
      <div className="toolbar">
        <button
          type="button"
          className="button secondary"
          disabled={page === 1}
          onClick={() => setPage(page - 1)}
        >
          Previous 100
        </button>
        <span>Batch {text(page)}</span>
        <button
          type="button"
          className="button secondary"
          disabled={rows(query.data).length < 100}
          onClick={() => setPage(page + 1)}
        >
          Next 100
        </button>
      </div>
    </section>
  );
}
