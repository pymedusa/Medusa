import type { HeaderContext } from "@tanstack/react-table";
import type { episodeTableFeatures } from "./episode-table-features";
import type { Episode } from "./library-data";
export function EpisodeSelectionHeader({
  table,
}: HeaderContext<typeof episodeTableFeatures, Episode, unknown>) {
  return (
    <input
      type="checkbox"
      aria-label="Select visible episodes"
      checked={table.getIsAllPageRowsSelected()}
      onChange={table.getToggleAllPageRowsSelectedHandler()}
    />
  );
}
