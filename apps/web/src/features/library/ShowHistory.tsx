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
  const rows = query.data?.filter((entry) => entry.season === season);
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
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Action</th>
              <th>Provider</th>
              <th>Release</th>
            </tr>
          </thead>
          <tbody>
            {rows?.map((entry) => (
              <tr key={entry.id}>
                <td>{entry.actionDate ?? entry.date}</td>
                <td>{entry.statusName}</td>
                <td>
                  {typeof entry.provider === "string" ? entry.provider : entry.provider?.name}
                </td>
                <td>{entry.resource}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows?.length === 0 && <p>No history for this selection.</p>}
    </section>
  );
}
