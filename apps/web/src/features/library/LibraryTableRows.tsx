import { useCallback } from "react";
import { flexRender, type Row } from "@tanstack/react-table";
import { useWindowVirtualizer } from "@tanstack/react-virtual";
import type { Show } from "../../lib/types";
import type { libraryTableFeatures } from "./use-library-table";
import { useLibraryViewport } from "./use-library-viewport";

export function LibraryTableRows({
  rows,
  layout,
  columns,
}: {
  rows: Row<typeof libraryTableFeatures, Show>[];
  layout: string;
  columns: number;
}) {
  // TanStack Virtual exposes a mutable instance; React Compiler must not cache its getters.
  "use no memo";
  const enabled = rows.length > 100;
  const { ref, offset } = useLibraryViewport<HTMLTableSectionElement>(enabled);
  const getItemKey = useCallback((index: number) => rows[index]!.id, [rows]);
  // This component opts out of Compiler memoization above and renders the instance directly.
  // oxlint-disable-next-line react/incompatible-library
  const virtualizer = useWindowVirtualizer({
    count: rows.length,
    enabled,
    getItemKey,
    estimateSize: () => (layout === "small" ? 103 : layout === "banner" ? 100 : 54),
    overscan: 6,
    scrollMargin: offset,
    initialRect: { width: window.innerWidth, height: window.innerHeight },
    useAnimationFrameWithResizeObserver: true,
  });
  const items = virtualizer.getVirtualItems();
  const first = items[0];
  const last = items[items.length - 1];
  const before = first ? first.start - offset : 0;
  const after = last ? virtualizer.getTotalSize() - (last.end - offset) : 0;
  const visible = enabled
    ? items.map((item) => ({ row: rows[item.index]!, index: item.index }))
    : rows.map((row, index) => ({ row, index }));
  return (
    <tbody ref={ref}>
      {enabled && before > 0 && (
        <tr className="library-virtual-spacer" aria-hidden="true">
          <td colSpan={columns} style={{ height: before }}>
            &nbsp;
          </td>
        </tr>
      )}
      {visible.map(({ row, index }) => (
        <tr
          key={row.id}
          ref={enabled ? virtualizer.measureElement : undefined}
          data-index={index}
          aria-rowindex={index + 3}
          data-stripe={index % 2 === 0 ? "odd" : "even"}
        >
          {row.getVisibleCells().map((cell) => (
            <td key={cell.id} data-column={cell.column.id}>
              {flexRender(cell.column.columnDef.cell, cell.getContext())}
            </td>
          ))}
        </tr>
      ))}
      {enabled && after > 0 && (
        <tr className="library-virtual-spacer" aria-hidden="true">
          <td colSpan={columns} style={{ height: after }}>
            &nbsp;
          </td>
        </tr>
      )}
    </tbody>
  );
}
