import { ExistingImportOptions, type ExistingShowOptions } from "./ExistingImportOptions";
import { ExistingImportTable } from "./ExistingImportTable";
import { useExistingImport } from "./use-existing-import";
import { errorText, type ExistingDirectory } from "./library-data";

export function ExistingImport({
  onChoose,
  onQueue,
}: {
  onChoose: (directory: ExistingDirectory) => void;
  onQueue?: (directories: ExistingDirectory[], options?: ExistingShowOptions) => void;
}) {
  const {
    rootSelection,
    setRootSelection,
    setExcluded,
    queued,
    prompt,
    setPrompt,
    customize,
    setCustomize,
    setDraft,
    roots,
    paths,
    selectedRoots,
    directories,
    options,
    folders,
    selected,
    batch,
  } = useExistingImport(onChoose, onQueue);
  return (
    <section className="panel">
      <h2>Existing library folders</h2>
      <p>
        Medusa can add existing shows using locally stored NFO/XML metadata. Shows without metadata
        will prompt you with the Add Show form.
      </p>
      <fieldset>
        <legend>Manage Directories</legend>
        {paths.map((path, index) => (
          <label key={path}>
            <input
              type="checkbox"
              checked={selectedRoots.includes(index)}
              onChange={(event) =>
                setRootSelection(
                  event.target.checked
                    ? [...selectedRoots, index].sort((a, b) => a - b)
                    : selectedRoots.filter((value) => value !== index),
                )
              }
            />
            {path}
          </label>
        ))}
      </fieldset>
      <label>
        <input
          type="checkbox"
          checked={prompt}
          onChange={(event) => setPrompt(event.target.checked)}
        />
        Prompt me to set settings for each show
      </label>
      <label>
        <input
          type="checkbox"
          checked={customize}
          onChange={(event) => setCustomize(event.target.checked)}
        />
        Use the customized options for each show
      </label>
      {customize && (
        <ExistingImportOptions
          value={options}
          onChange={(patch) => setDraft((value) => ({ ...value, ...patch }))}
        />
      )}
      <p>Select the shows you would like to add.</p>
      <div className="toolbar">
        <button
          type="button"
          disabled={batch.isPending || !selected.length || directories.isFetching}
          onClick={() => batch.mutate()}
        >
          Start
        </button>
        <button
          className="button secondary"
          type="button"
          onClick={() => void directories.refetch()}
          disabled={directories.isFetching || rootSelection?.length === 0}
        >
          Rescan folders
        </button>
      </div>
      {directories.isFetching && <output>Scanning existing shows…</output>}
      {rootSelection?.length === 0 && <p>No folders selected.</p>}
      {(directories.error || roots.error || batch.error) && (
        <p className="error" role="alert">
          {errorText(directories.error || roots.error || batch.error)}
        </p>
      )}
      {directories.data?.length === 0 && (
        <p>No folders found. Configure a library root in general settings first.</p>
      )}
      {queued.length > 0 && <output>{queued.length} shows queued for addition.</output>}
      <label>
        <input
          type="checkbox"
          checked={
            selected.length > 0 &&
            selected.length ===
              folders.filter(
                (directory) => !directory.alreadyAdded && !queued.includes(directory.path),
              ).length
          }
          onChange={(event) =>
            setExcluded(event.target.checked ? [] : folders.map((directory) => directory.path))
          }
        />
        Select all available directories
      </label>
      <div className="table-scroll">
        <ExistingImportTable
          directories={folders}
          selected={selected.map((directory) => directory.path)}
          queued={queued}
          onToggle={(path) =>
            setExcluded((values) =>
              values.includes(path) ? values.filter((value) => value !== path) : [...values, path],
            )
          }
          onChoose={onChoose}
        />
      </div>
    </section>
  );
}
