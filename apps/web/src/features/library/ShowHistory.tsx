import { useMemo } from "react";
import { DisplayDate } from "../../components/DisplayDate";
import { RecordTable } from "../../components/RecordTable";
import { useRecordTable, type RecordColumn } from "../../components/use-record-table";
import { queryKeys } from "../../lib/query-keys";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../../lib/api";
import { errorText } from "./library-data";

interface HistoryEntry {
  id: number;
  actionDate?: string;
  date?: string;
  statusName?: string;
  resource?: string;
  season: number;
  episode: number;
  provider?: { name?: string } | string;
}
const columns: RecordColumn<HistoryEntry>[] = [
  {
    id: "date",
    header: "Date",
    accessorFn: (entry) => entry.actionDate ?? entry.date,
    cell: ({ getValue }) => <DisplayDate value={getValue()} seconds />,
  },
  { accessorKey: "statusName", header: "Action" },
  {
    id: "provider",
    header: "Provider",
    accessorFn: (entry) =>
      typeof entry.provider === "string" ? entry.provider : entry.provider?.name,
  },
  { accessorKey: "resource", header: "Release" },
];
const rowId = (entry: HistoryEntry) => String(entry.id);
export function ShowHistory({
  slug,
  season,
  episode,
}: {
  slug: string;
  season: number;
  episode?: number;
}) {
  const query = useQuery({
    queryKey: queryKeys.showHistory({ slug, season, episode }),
    queryFn: async () => {
      const path =
        episode === undefined
          ? `history/${slug}?limit=1000`
          : `history/${slug}/episode/s${String(season).padStart(2, "0")}e${String(episode).padStart(2, "0")}`;
      try {
        return await api<HistoryEntry[]>(path);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return [];
        throw error;
      }
    },
  });
  const rows = useMemo(
    () => (query.data ?? []).filter((entry) => entry.season === season),
    [query.data, season],
  );
  const table = useRecordTable({ data: rows, columns, getRowId: rowId });
  return (
    <section className="panel">
      <h2>History</h2>
      {query.isPending && <output>Loading history…</output>}
      {query.error && (
        <p className="error" role="alert">
          {errorText(query.error)}
        </p>
      )}
      <div className="table-scroll">
        <RecordTable table={table} caption="Episode history" />
      </div>
      {query.isSuccess && rows.length === 0 && <p>No history for this selection.</p>}
    </section>
  );
}
