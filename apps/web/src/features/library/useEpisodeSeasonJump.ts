import { useEffect, useRef } from "react";
import type { EpisodeTableInstance } from "./episode-table-features";
import type { SeasonJump } from "./useSeasonJump";
export function useEpisodeSeasonJump(
  table: EpisodeTableInstance,
  request: SeasonJump | null | undefined,
  paginate: boolean,
) {
  const completed = useRef<SeasonJump | null>(null);
  const pageIndex = table.state.pagination.pageIndex;
  const pageSize = table.state.pagination.pageSize;
  const rows = table.getSortedRowModel().rows;
  useEffect(() => {
    if (!request || completed.current === request) return;
    const index = rows.findIndex((row) => row.original.season === request.season);
    if (index < 0) return;
    const page = paginate ? Math.floor(index / pageSize) : 0;
    if (paginate && page !== pageIndex) {
      // Synchronize fragment navigation with this table's own page, including browser history.
      // oxlint-disable-next-line react-doctor/no-pass-live-state-to-parent
      table.setPageIndex(page);
      return;
    }
    const frame = requestAnimationFrame(() => {
      document
        .getElementById(`season-${request.season}`)
        ?.scrollIntoView({ behavior: "smooth", block: "start" });
      completed.current = request;
    });
    return () => cancelAnimationFrame(frame);
  }, [request, pageIndex, pageSize, paginate, rows, table]);
}
