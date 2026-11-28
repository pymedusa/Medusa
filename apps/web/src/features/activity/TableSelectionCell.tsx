import type { CellContext } from "@tanstack/react-table";
import type { dataTableFeatures } from "./useDataTable";
import { text } from "./data";
import type { Row } from "./data";
export function TableSelectionCell({ row }: CellContext<typeof dataTableFeatures, Row, unknown>) {
  return (
    <input
      type="checkbox"
      aria-label={`Select ${text(row.original.title ?? row.original.name ?? row.original.episodeTitle ?? row.original.release ?? row.id)}`}
      checked={row.getIsSelected()}
      onChange={row.getToggleSelectedHandler()}
    />
  );
}
