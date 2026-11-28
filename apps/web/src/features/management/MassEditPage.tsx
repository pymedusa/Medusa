import { DataTable } from "../activity/DataTable";
import { message, slug } from "../activity/data";
import { useBulkShows } from "./useBulkShows";
import { BulkEditForm } from "./BulkEditForm";
import { BulkResult } from "./BulkResult";
const fields = [
  { key: "title", label: "Show name" },
  { key: "id.slug", label: "Identifier" },
  { key: "config.location", label: "Location" },
];
export function MassEditPage() {
  const state = useBulkShows();
  return (
    <section>
      <div className="page-heading">
        <h1>Mass Edit</h1>
      </div>
      {state.query.isPending && <output>Loading shows…</output>}
      {(state.query.error || state.mutation.error) && (
        <p role="alert" className="error">
          {message(state.query.error ?? state.mutation.error)}
        </p>
      )}
      {state.mutation.isSuccess && <BulkResult result={state.mutation.data} />}
      <DataTable
        data={state.shows}
        fields={fields}
        caption="Shows"
        selected={state.selection}
        onSelectionChange={state.setSelection}
        rowId={slug}
      />
      <BulkEditForm shows={state.shows} selected={state.selected} mutation={state.mutation} />
    </section>
  );
}
