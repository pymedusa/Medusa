import { AppLink } from "../../components/AppLink";
import { useState } from "react";
import { AddShowForm } from "./AddShowForm";
import { ExistingImport } from "./ExistingImport";
import { ShowSearchForm } from "./ShowSearchForm";
import { indexerNames, type ExistingDirectory, type IndexerResult } from "./library-data";

export function AddShowPage({ mode }: { mode?: string }) {
  const [selected, setSelected] = useState<IndexerResult | null>(null);
  const [directory, setDirectory] = useState<ExistingDirectory | null>(null);
  const [added, setAdded] = useState("");
  const initialQuery = new URLSearchParams(window.location.search).get("query") ?? "";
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
        <AppLink href="/library">Back to library</AppLink>
      </div>
      {added && (
        <p className="success" role="status">
          {added} was queued for addition. Episodes and metadata will appear as they are fetched.
        </p>
      )}
      {mode === "existing" && <ExistingImport onChoose={chooseDirectory} />}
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
          onAdded={() => {
            setAdded(selected.title);
            setSelected(null);
            setDirectory(null);
          }}
        />
      )}
    </section>
  );
}
