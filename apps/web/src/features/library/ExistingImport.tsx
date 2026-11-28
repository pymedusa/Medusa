import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { errorText, type ExistingDirectory } from "./library-data";

export function ExistingImport({ onChoose }: { onChoose: (directory: ExistingDirectory) => void }) {
  const directories = useQuery({
    queryKey: ["existing-series"],
    queryFn: () => api<ExistingDirectory[]>("internal/existingSeries"),
  });
  return (
    <section className="panel">
      <h2>Existing library folders</h2>
      <p className="muted">
        Folders inside your configured library roots. Match each show to an indexer before
        importing.
      </p>
      <button
        className="button secondary"
        type="button"
        onClick={() => void directories.refetch()}
        disabled={directories.isFetching}
      >
        Rescan folders
      </button>
      {directories.isPending && <p role="status">Scanning existing shows…</p>}
      {directories.error && (
        <p className="error" role="alert">
          {errorText(directories.error)}
        </p>
      )}
      {directories.data?.length === 0 && (
        <p>No folders found. Configure a library root in general settings first.</p>
      )}
      <ul className="result-list">
        {directories.data?.map((directory) => (
          <li key={directory.path} className="toolbar">
            <div>
              <strong>
                {directory.metadata.seriesName ?? directory.path.split(/[\\/]/).pop()}
              </strong>
              <p className="muted">{directory.path}</p>
            </div>
            <button
              type="button"
              className="button secondary"
              disabled={directory.alreadyAdded}
              onClick={() => onChoose(directory)}
            >
              {directory.alreadyAdded ? "Already added" : "Import"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
