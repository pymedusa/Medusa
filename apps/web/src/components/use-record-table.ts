import { rowSelectionFeature, tableFeatures, useTable } from "@tanstack/react-table";
import type { ColumnDef, OnChangeFn, RowSelectionState, RowData } from "@tanstack/react-table";

export const recordTableFeatures = tableFeatures({ rowSelectionFeature });
export type RecordColumn<T extends RowData> = ColumnDef<typeof recordTableFeatures, T>;

export function useRecordTable<T extends RowData>({
  data,
  columns,
  getRowId,
  selection,
  onSelectionChange,
}: {
  data: T[];
  columns: RecordColumn<T>[];
  getRowId: (row: T) => string;
  selection?: RowSelectionState;
  onSelectionChange?: OnChangeFn<RowSelectionState>;
}) {
  return useTable({
    features: recordTableFeatures,
    data,
    columns,
    getRowId,
    ...(selection
      ? { state: { rowSelection: selection }, onRowSelectionChange: onSelectionChange }
      : {}),
  });
}
