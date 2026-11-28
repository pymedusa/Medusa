import { AppLink } from "../../components/AppLink";
import { useState } from "react";
import { AddShowForm } from "./AddShowForm";
import type { ExistingShowOptions } from "./ExistingImportOptions";
import { ExistingImport } from "./ExistingImport";
import { ShowSearchForm } from "./ShowSearchForm";
import { indexerNames, type ExistingDirectory, type IndexerResult } from "./library-data";

export function AddShowPage({ mode }: { mode?: string }) {
  const [selected, setSelected] = useState<IndexerResult | null>(null);
  const [directory, setDirectory] = useState<ExistingDirectory | null>(null);
  const [remaining, setRemaining] = useState<ExistingDirectory[]>([]);
  const [preset, setPreset] = useState<ExistingShowOptions>();
  const [added, setAdded] = useState("");
  const initialQuery = new URLSearchParams(window.location.search).get("showName") ?? "";
  function chooseDirectory(value: ExistingDirectory) {
    setDirectory(value);
    const metadata = value.metadata;
    setSelected(
      metadata.indexer && metadata.seriesId
        ? {
            indexer: indexerNames[metadata.indexer] ?? "tvdb",
            indexerId: metadata.indexer,
            id: metadata.seriesId,
            title: metadata.seriesName ?? value.path,
            date: "",
            network: "",
            added: false,
          }
        : null,
    );
  }
  return (
    <section>
      <div className="page-heading">
        <h1>{mode === "existing" ? "Import existing shows" : "Add a show"}</h1>
        <AppLink href="/home">Back to library</AppLink>
      </div>
      {remaining.length > 0 && <p>{remaining.length} shows waiting for review.</p>}
      {added && (
        <output className="success">
          {added} was queued for addition. Episodes and metadata will appear as they are fetched.
        </output>
      )}
      {mode === "existing" && (
        <ExistingImport
          onChoose={(value) => {
            setRemaining([]);
            setPreset(undefined);
            chooseDirectory(value);
          }}
          onQueue={(directories, options) => {
            setPreset(options);
            setRemaining(directories.slice(1));
            if (directories[0]) chooseDirectory(directories[0]);
          }}
        />
      )}
      {(mode !== "existing" || directory) && (
        <ShowSearchForm
          key={directory?.path ?? "new"}
          initialQuery={
            directory?.metadata.seriesName ?? directory?.path.split(/[\\/]/).pop() ?? initialQuery
          }
          onSelect={setSelected}
        />
      )}
      {selected && (
        <AddShowForm
          key={`${selected.indexerId}-${selected.id}-${directory?.path ?? ""}`}
          show={selected}
          directory={directory?.path}
          preset={preset}
          onAdded={() => {
            setAdded(selected.title);
            const next = remaining[0];
            if (next) {
              setRemaining(remaining.slice(1));
              chooseDirectory(next);
            } else {
              setSelected(null);
              setDirectory(null);
              setPreset(undefined);
            }
          }}
        />
      )}
    </section>
  );
}
