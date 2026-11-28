import { useMutation } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { ShowSearchForm } from "./ShowSearchForm";
import {
  errorText,
  indexerNames,
  json,
  type IndexerResult,
  type LibraryShow,
} from "./library-data";

export function ChangeIndexerPanel({ show }: { show: LibraryShow }) {
  const change = useMutation({
    mutationFn: (selected: IndexerResult) =>
      api(
        "series/changeindexer",
        json("POST", {
          oldSlug: show.id.slug,
          newSlug: `${indexerNames[selected.indexerId] ?? selected.indexer}${selected.id}`,
        }),
      ),
  });
  return (
    <details className="panel">
      <summary>Change metadata indexer</summary>
      <p>
        Match this show to another indexer. Medusa will queue the change and update the show
        metadata.
      </p>
      {change.error && (
        <p role="alert" className="error">
          {errorText(change.error)}
        </p>
      )}
      {change.isSuccess ? (
        <p role="status" className="success">
          Indexer change queued. Return to the library when the update completes.
        </p>
      ) : change.isPending ? (
        <p role="status">Queuing indexer change…</p>
      ) : (
        <ShowSearchForm
          initialQuery={show.title}
          onSelect={(selected) => {
            if (window.confirm(`Change ${show.title} to ${selected.indexer} (${selected.id})?`))
              change.mutate(selected);
          }}
        />
      )}
    </details>
  );
}
