import { useState } from "react";
import { AppLink } from "../../components/AppLink";
import { DataTable } from "../activity/DataTable";
import { message, slug, text } from "../activity/data";
import type { Row } from "../activity/data";
import { useBulkShows } from "./useBulkShows";
import { BulkResult } from "./BulkResult";
import { ShowConfigToggle } from "./ShowConfigToggle";
const actions = [
  ["update", "Update"],
  ["rescan", "Rescan"],
  ["rename", "Rename"],
  ["subtitle", "Search subtitle"],
  ["image", "Update image"],
  ["remove", "Remove"],
  ["delete", "Delete files"],
] as const;
export function MassUpdatePage() {
  const state = useBulkShows();
  const [operations, setOperations] = useState<Record<string, string[]>>({});
  const [confirmed, setConfirmed] = useState(false);
  function toggle(action: string, show: string, checked: boolean) {
    setOperations((current) => ({
      ...current,
      [action]: checked
        ? [...(current[action] ?? []), show]
        : (current[action] ?? []).filter((value) => value !== show),
    }));
    setConfirmed(false);
  }
  const destructive = Boolean(operations.delete?.length || operations.remove?.length);
  const count = Object.values(operations).reduce((total, items) => total + items.length, 0);
  const fields = [
    {
      key: "title",
      label: "Show name",
      render: (row: Row) => (
        <AppLink href={`/home/displayShow?showslug=${encodeURIComponent(slug(row))}`}>
          {text(row.title)}
        </AppLink>
      ),
    },
    ...(
      [
        ["sports", "Sports"],
        ["scene", "Scene"],
        ["anime", "Anime"],
        ["seasonFolders", "Season folders"],
        ["dvdOrder", "DVD order"],
        ["paused", "Paused"],
        ["subtitlesEnabled", "Subtitle"],
      ] as const
    ).map(([option, label]) => ({
      key: `config.${option}`,
      label,
      render: (row: Row) => <ShowConfigToggle show={row} option={option} label={label} />,
    })),
    ...actions.map(([action, label]) => ({
      key: action,
      label,
      render: (row: Row) => (
        <input
          type="checkbox"
          aria-label={`${label} ${text(row.title)}`}
          checked={operations[action]?.includes(slug(row)) ?? false}
          onChange={(event) => toggle(action, slug(row), event.target.checked)}
        />
      ),
    })),
  ];
  return (
    <section>
      <div className="page-heading">
        <h1>Mass Update</h1>
        <div className="toolbar">
          <AppLink
            className="button secondary"
            href="/manage/massEdit"
            onClick={() =>
              sessionStorage.setItem("medusa-mass-edit-selection", JSON.stringify(state.selected))
            }
          >
            Edit Selected ({state.selected.length})
          </AppLink>
          <button
            type="button"
            className="button"
            disabled={!count || state.mutation.isPending || (destructive && !confirmed)}
            onClick={() =>
              state.mutation.mutate(
                { path: "massupdate", data: operations },
                {
                  onSuccess: () => {
                    setOperations({});
                    setConfirmed(false);
                  },
                },
              )
            }
          >
            Trigger Actions
          </button>
        </div>
      </div>
      <div className="toolbar">
        {actions.map(([action, label]) => (
          <label key={action}>
            <input
              type="checkbox"
              aria-label={`${label} all shows`}
              checked={state.shows.length > 0 && operations[action]?.length === state.shows.length}
              onChange={(event) => {
                setOperations((current) => ({
                  ...current,
                  [action]: event.target.checked ? state.shows.map(slug) : [],
                }));
                setConfirmed(false);
              }}
            />
            {label}
          </label>
        ))}
      </div>
      {destructive && (
        <label>
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          I confirm removal of the selected shows
          {operations.delete?.length ? " and deletion of their media files" : ""}.
        </label>
      )}
      {state.query.isPending && <output>Loading shows…</output>}
      {(state.query.error || state.mutation.error) && (
        <p role="alert" className="error">
          {message(state.query.error ?? state.mutation.error)}
        </p>
      )}
      {state.mutation.isSuccess && <BulkResult result={state.mutation.data} />}
      <DataTable
        caption="Shows"
        data={state.shows}
        fields={fields}
        selected={state.selection}
        onSelectionChange={state.setSelection}
        rowId={slug}
      />
    </section>
  );
}
