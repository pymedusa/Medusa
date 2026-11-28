import { useManagedEpisodes } from "./useManagedEpisodes";
import { DataTable } from "../activity/DataTable";
import { message, rows, text } from "../activity/data";
const statuses = [
  { value: "2", label: "Snatched" },
  { value: "3", label: "Wanted" },
  { value: "4", label: "Downloaded" },
  { value: "5", label: "Skipped" },
  { value: "6", label: "Archived" },
  { value: "7", label: "Ignored" },
  { value: "11", label: "Failed" },
];
const columns = [
  { key: "showName", label: "Show" },
  { key: "slug", label: "Episode" },
  { key: "name", label: "Title" },
  { key: "subtitles", label: "Subtitle languages" },
];
export function EpisodeManagementPage({ subtitles = false }: { subtitles?: boolean }) {
  const {
    query,
    languages,
    filter,
    setFilter,
    target,
    setTarget,
    selection,
    setSelection,
    data,
    chosen,
    mutation,
  } = useManagedEpisodes(subtitles);
  return (
    <section>
      <div className="page-heading">
        <h1>{subtitles ? "Missing Subtitles" : "Episode Overview"}</h1>
        <p className="muted">Choose episodes individually or select all matching your filter.</p>
      </div>
      <div className="toolbar">
        <label className="field">
          {subtitles ? "Missing language" : "Current status"}
          <select
            value={filter}
            onChange={(event) => {
              setFilter(event.target.value);
              setSelection({});
            }}
          >
            {subtitles ? (
              <>
                <option value="all">Any configured language</option>
                {rows(languages.data?.wantedLanguages).map((language) => (
                  <option key={text(language.id)} value={text(language.id)}>
                    {text(language.name)}
                  </option>
                ))}
              </>
            ) : (
              statuses.map((status) => (
                <option key={status.value} value={status.value}>
                  {status.label}
                </option>
              ))
            )}
          </select>
        </label>
        {!subtitles && (
          <label className="field">
            Change to
            <select value={target} onChange={(event) => setTarget(event.target.value)}>
              {statuses
                .filter((status) => status.value !== "2")
                .map((status) => (
                  <option key={status.value} value={status.value}>
                    {status.label}
                  </option>
                ))}
            </select>
          </label>
        )}
        <button
          type="button"
          className="button"
          disabled={!chosen.length || mutation.isPending}
          onClick={() => mutation.mutate()}
        >
          {mutation.isPending
            ? "Working…"
            : subtitles
              ? `Search ${chosen.length} episodes`
              : `Update ${chosen.length} episodes`}
        </button>
      </div>
      {query.isPending && <output>Loading episodes…</output>}
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {mutation.isSuccess && (
        <output className="success">Processed {text(mutation.data?.count)} episodes.</output>
      )}
      <DataTable
        data={data}
        fields={columns}
        caption="Episodes"
        selected={selection}
        onSelectionChange={setSelection}
        rowId={(row) => String(row.key)}
      />
    </section>
  );
}
