import { queryKeys } from "../../lib/query-keys";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { RowSelectionState } from "@tanstack/react-table";
import { api } from "../../lib/api";
import { DataTable } from "../activity/DataTable";
import { jsonBody, message, rows } from "../activity/data";
const columns = [
  { key: "release", label: "Release" },
  { key: "size", label: "Size in bytes" },
  { key: "provider.name", label: "Provider" },
];
export function FailedDownloadsPage() {
  const client = useQueryClient();
  const [limit, setLimit] = useState("100");
  const [selection, setSelection] = useState<RowSelectionState>({});
  const query = useQuery({
    queryKey: queryKeys.failedDownloads({ limit }),
    queryFn: () => api<unknown>(`internal/getFailed?limit=${limit}`),
  });
  const selected = rows(query.data)
    .filter((row) => selection[String(row.id)])
    .map((row) => row.id);
  const mutation = useMutation({
    mutationFn: () => api("internal/removeFailed", jsonBody({ remove: selected })),
    onSuccess: () => {
      setSelection({});
      void client.invalidateQueries({ queryKey: ["failed-downloads"] });
    },
  });
  return (
    <section>
      <div className="page-heading">
        <h1>Failed Downloads</h1>
        <p className="muted">
          Remove failed-release records to allow those releases to be considered again.
        </p>
      </div>
      <div className="toolbar">
        <label className="field">
          Records
          <select
            value={limit}
            onChange={(event) => {
              setLimit(event.target.value);
              setSelection({});
            }}
          >
            {["100", "250", "500", "0"].map((value) => (
              <option key={value} value={value}>
                {value === "0" ? "All" : value}
              </option>
            ))}
          </select>
        </label>
        <button
          className="button"
          type="button"
          disabled={!selected.length || mutation.isPending}
          onClick={() => mutation.mutate()}
        >
          Remove {selected.length} selected records
        </button>
      </div>
      {query.isPending && <output>Loading failed downloads…</output>}
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {mutation.isSuccess && <output className="success">Selected failed records removed.</output>}
      <DataTable
        data={rows(query.data)}
        fields={columns}
        caption="Failed downloads"
        selected={selection}
        onSelectionChange={setSelection}
        rowId={(row) => String(row.id)}
      />
    </section>
  );
}
