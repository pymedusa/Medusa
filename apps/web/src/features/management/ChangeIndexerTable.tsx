import { useMemo } from "react";
import type { Dispatch, SetStateAction } from "react";
import type { RowSelectionState } from "@tanstack/react-table";
import { AppLink } from "../../components/AppLink";
import { RecordTable } from "../../components/RecordTable";
import { useRecordTable, type RecordColumn } from "../../components/use-record-table";
import { slug, text } from "../activity/data";
import type { Row } from "../activity/data";
import { ChangeIndexerFields, type IndexerChoice } from "./ChangeIndexerFields";

interface IndexerRecord {
  id: string;
  show: Row;
  choice: IndexerChoice;
  onChange: (choice: IndexerChoice) => void;
  status: string;
}
const columns: RecordColumn<IndexerRecord>[] = [
  {
    id: "selection",
    header: ({ table }) => (
      <input
        type="checkbox"
        aria-label="Select all shows"
        checked={table.getIsAllRowsSelected()}
        onChange={table.getToggleAllRowsSelectedHandler()}
      />
    ),
    cell: ({ row }) => (
      <input
        type="checkbox"
        aria-label={`Select ${text(row.original.show.title)}`}
        checked={row.getIsSelected()}
        onChange={row.getToggleSelectedHandler()}
      />
    ),
  },
  {
    id: "show",
    header: "Show",
    accessorFn: (record) => text(record.show.title),
    cell: ({ row }) => (
      <AppLink href={`/home/displayShow?showslug=${encodeURIComponent(row.id)}`}>
        {text(row.original.show.title)}
      </AppLink>
    ),
  },
  { accessorKey: "id", header: "Current indexer" },
  {
    id: "new-indexer",
    header: "New indexer",
    cell: ({ row }) => (
      <ChangeIndexerFields
        show={row.original.show}
        choice={row.original.choice}
        onChange={row.original.onChange}
      />
    ),
  },
  { accessorKey: "status", header: "Status" },
];
const emptyChoice: IndexerChoice = { indexer: "tvdb", identifier: "" };
const rowId = (record: IndexerRecord) => record.id;
export function ChangeIndexerTable({
  shows,
  choices,
  setChoices,
  selection,
  setSelection,
  results,
}: {
  shows: Row[];
  choices: Record<string, IndexerChoice>;
  setChoices: Dispatch<SetStateAction<Record<string, IndexerChoice>>>;
  selection: RowSelectionState;
  setSelection: Dispatch<SetStateAction<RowSelectionState>>;
  results?: { id: string; status: string }[];
}) {
  const data = useMemo(
    () =>
      shows.map((show) => {
        const id = slug(show);
        return {
          id,
          show,
          choice: choices[id] ?? emptyChoice,
          onChange: (choice: IndexerChoice) =>
            setChoices((current) => ({ ...current, [id]: choice })),
          status: results?.find((result) => result.id === id)?.status ?? "Not started",
        };
      }),
    [shows, choices, setChoices, results],
  );
  const table = useRecordTable({
    data,
    columns,
    getRowId: rowId,
    selection,
    onSelectionChange: setSelection,
  });
  return <RecordTable table={table} caption="Change show indexers" />;
}
