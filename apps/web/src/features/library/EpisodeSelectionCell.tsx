import type { CellContext } from "@tanstack/react-table";
import type { episodeTableFeatures } from "./episode-table-features";
import type { Episode } from "./library-data";
export function EpisodeSelectionCell({
  row,
}: CellContext<typeof episodeTableFeatures, Episode, unknown>) {
  return (
    <input
      type="checkbox"
      aria-label={`Select ${row.original.slug} ${row.original.title}`}
      checked={row.getIsSelected()}
      onChange={row.getToggleSelectedHandler()}
    />
  );
}
