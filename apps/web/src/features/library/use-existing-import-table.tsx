import { useMemo } from "react";
import { useRecordTable, type RecordColumn } from "../../components/use-record-table";
import { indexerNames, type ExistingDirectory } from "./library-data";
export function useExistingImportTable({
  directories,
  selected,
  queued,
  onToggle,
  onChoose,
}: {
  directories: ExistingDirectory[];
  selected: string[];
  queued: string[];
  onToggle: (path: string) => void;
  onChoose: (directory: ExistingDirectory) => void;
}) {
  const columns = useMemo<RecordColumn<ExistingDirectory>[]>(
    () => [
      {
        id: "selected",
        header: "Select",
        cell: ({ row }) => (
          <input
            type="checkbox"
            aria-label={`Select ${row.original.path}`}
            checked={selected.includes(row.original.path)}
            disabled={row.original.alreadyAdded || queued.includes(row.original.path)}
            onChange={() => onToggle(row.original.path)}
          />
        ),
      },
      { id: "directory", accessorKey: "path", header: "Directory" },
      {
        id: "name",
        accessorFn: (directory) => directory.metadata.seriesName ?? "?",
        header: "Show Name (tvshow.nfo)",
      },
      {
        id: "indexer",
        accessorFn: (directory) => indexerNames[directory.metadata.indexer ?? 0] ?? "All Indexers",
        header: "Indexer",
      },
      {
        id: "action",
        header: "Action",
        cell: ({ row }) => (
          <button
            type="button"
            disabled={row.original.alreadyAdded || queued.includes(row.original.path)}
            onClick={() => onChoose(row.original)}
          >
            {row.original.alreadyAdded
              ? "Already added"
              : queued.includes(row.original.path)
                ? "Queued"
                : "Import"}
          </button>
        ),
      },
    ],
    [selected, queued, onChoose, onToggle],
  );
  const table = useRecordTable({
    data: directories,
    columns,
    getRowId: (directory) => directory.path,
  });
  return table;
}
