import type { RowSelectionState } from "@tanstack/react-table";
import { RecordTable } from "../../components/RecordTable";
import { useRecordTable, type RecordColumn } from "../../components/use-record-table";
import { queryKeys } from "../../lib/query-keys";
import { AppLink } from "../../components/AppLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { errorText, json, showPath, type Episode } from "./library-data";

const columns: RecordColumn<Episode>[] = [
  {
    id: "selection",
    header: ({ table }) => (
      <input
        type="checkbox"
        aria-label="Select all rename candidates"
        checked={table.getIsAllRowsSelected()}
        onChange={table.getToggleAllRowsSelectedHandler()}
      />
    ),
    cell: ({ row }) => (
      <input
        type="checkbox"
        aria-label={`Rename ${row.original.slug}`}
        checked={row.getIsSelected()}
        onChange={row.getToggleSelectedHandler()}
      />
    ),
  },
  {
    id: "episode",
    header: "Episode",
    accessorFn: (episode) => `${episode.slug} · ${episode.title}`,
  },
  { id: "file", header: "Current file", accessorFn: (episode) => episode.file?.location },
  { id: "path", header: "Proposed path", accessorFn: (episode) => episode.file?.properPath },
];
const emptyEpisodes: Episode[] = [];
const rowId = (episode: Episode) => episode.slug;
export function RenamePage({ slug }: { slug: string }) {
  const client = useQueryClient();
  const [selection, setSelection] = useState<RowSelectionState>({});
  const preview = useQuery({
    queryKey: queryKeys.renamePreview({ slug }),
    enabled: false,
    queryFn: () =>
      api<Episode[]>(`series/${slug}/operation`, json("POST", { type: "TEST_RENAME" })),
  });
  const table = useRecordTable({
    data: preview.data ?? emptyEpisodes,
    columns,
    getRowId: rowId,
    selection,
    onSelectionChange: setSelection,
  });
  const selected = table.getSelectedRowModel().rows.map((row) => row.id);
  const rename = useMutation({
    mutationFn: () =>
      api(
        `series/${slug}/operation`,
        json("POST", { type: "RENAME_EPISODES", episodes: selected }),
      ),
    onSuccess: () => {
      setSelection({});
      void client.invalidateQueries({ queryKey: queryKeys.episodes({ slug }) });
      void preview.refetch();
    },
  });
  return (
    <section>
      <AppLink href={showPath(slug)}>← Back to show</AppLink>
      <h1>Preview episode renaming</h1>
      <div className="panel">
        <p>Review the current file and proposed path before applying your naming settings.</p>
        <div className="toolbar">
          <button
            type="button"
            className="button secondary"
            disabled={preview.isFetching || rename.isPending}
            onClick={() => {
              setSelection({});
              void preview.refetch();
            }}
          >
            {preview.isFetching ? "Building preview…" : "Generate preview"}
          </button>
          <button
            type="button"
            className="button"
            disabled={!selected.length || rename.isPending}
            onClick={() => rename.mutate()}
          >
            {rename.isPending ? "Renaming…" : `Rename ${selected.length} selected episodes`}
          </button>
        </div>
        {(preview.error || rename.error) && (
          <p role="alert" className="error">
            {errorText(preview.error || rename.error)}
          </p>
        )}
        {rename.isSuccess && <output className="success">Selected episodes renamed.</output>}
        <div className="table-scroll">
          <RecordTable table={table} caption="Episode rename preview" />
        </div>
        {preview.isSuccess && !preview.data.length && <p>No downloaded episode files to rename.</p>}
      </div>
    </section>
  );
}
