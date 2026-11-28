import type { RowData } from "@tanstack/react-table";
import { flexRender } from "@tanstack/react-table";
import type { useRecordTable } from "./use-record-table";

export function RecordTable<T extends RowData>({
  table,
  caption,
}: {
  table: ReturnType<typeof useRecordTable<T>>;
  caption: string;
}) {
  return (
    <table>
      <caption className="sr-only">{caption}</caption>
      <thead>
        {table.getHeaderGroups().map((group) => (
          <tr key={group.id}>
            {group.headers.map((header) => (
              <th key={header.id} scope="col">
                {header.isPlaceholder
                  ? null
                  : flexRender(header.column.columnDef.header, header.getContext())}
              </th>
            ))}
          </tr>
        ))}
      </thead>
      <tbody>
        {table.getRowModel().rows.map((row) => (
          <tr key={row.id}>
            {row.getAllCells().map((cell) => (
              <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
