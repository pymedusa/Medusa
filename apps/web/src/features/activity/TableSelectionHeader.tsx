import type { HeaderContext } from "@tanstack/react-table";
import type { dataTableFeatures } from "./useDataTable";
import type { Row } from "./data";
export function TableSelectionHeader({
  table,
}: HeaderContext<typeof dataTableFeatures, Row, unknown>) {
  return (
    <input
      type="checkbox"
      aria-label="Select all rows"
      checked={table.getIsAllRowsSelected()}
      onChange={table.getToggleAllRowsSelectedHandler()}
    />
  );
}
