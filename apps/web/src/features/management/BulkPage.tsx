import { BulkResult } from "./BulkResult";
import { useState } from "react";
import { DataTable } from "../activity/DataTable";
import { message, slug } from "../activity/data";
import { useBulkShows } from "./useBulkShows";
import { BulkEditForm } from "./BulkEditForm";
const columns = [
  { key: "title", label: "Show" },
  { key: "id.slug", label: "Identifier" },
  { key: "status", label: "Status" },
  { key: "config.paused", label: "Paused" },
  { key: "config.location", label: "Location" },
];
const actions = [
  { value: "update", label: "Update metadata" },
  { value: "rescan", label: "Rescan files" },
  { value: "rename", label: "Rename episodes" },
  { value: "subtitle", label: "Search subtitles" },
  { value: "image", label: "Refresh images" },
  { value: "remove", label: "Remove from library (keep files)" },
  { value: "delete", label: "Remove and delete media files" },
];
export function BulkPage({ edit = false }: { edit?: boolean }) {
  const { query, shows, selection, setSelection, selected, mutation } = useBulkShows();
  const [action, setAction] = useState("update");
  const [confirmed, setConfirmed] = useState(false);
  const destructive = action === "delete" || action === "remove";
  return (
    <section>
      <div className="page-heading">
        <h1>{edit ? "Edit shows in bulk" : "Manage shows"}</h1>
        <p className="muted">Select shows, then apply an operation to your selection.</p>
      </div>
      {query.isPending && <output>Loading shows…</output>}
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {mutation.isSuccess && <BulkResult result={mutation.data} />}
      <DataTable
        data={shows}
        fields={columns}
        caption="Shows"
        selected={selection}
        onSelectionChange={setSelection}
        rowId={slug}
      />
      {edit ? (
        <BulkEditForm shows={shows} selected={selected} mutation={mutation} />
      ) : (
        <div className="panel space-y-4">
          <label className="field">
            Operation
            <select
              value={action}
              onChange={(event) => {
                setAction(event.target.value);
                setConfirmed(false);
              }}
            >
              {actions.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          {destructive && (
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.target.checked)}
              />{" "}
              {action === "delete"
                ? "I understand that selected media files will be deleted."
                : "Remove the selected shows from Medusa."}
            </label>
          )}
          <button
            type="button"
            className="button"
            disabled={!selected.length || mutation.isPending || (destructive && !confirmed)}
            onClick={() => mutation.mutate({ path: "massupdate", data: { [action]: selected } })}
          >
            {mutation.isPending ? "Submitting…" : `Apply to ${selected.length} shows`}
          </button>
        </div>
      )}
    </section>
  );
}
