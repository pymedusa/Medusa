import { BulkQualityFields } from "./BulkQualityFields";
import { RootDirectoryFields } from "./RootDirectoryFields";
import { useState } from "react";
import type { Row } from "../activity/data";
import { record, slug } from "../activity/data";
import type { UseMutationResult } from "@tanstack/react-query";
const toggleFields = [
  "paused",
  "anime",
  "sports",
  "scene",
  "airByDate",
  "seasonFolders",
  "subtitles",
  "dvdOrder",
] as const;
const initial: Record<string, unknown> = {
  paused: null,
  defaultEpisodeStatus: null,
  anime: null,
  sports: null,
  scene: null,
  airByDate: null,
  seasonFolders: null,
  subtitles: null,
  qualities: { allowed: [], preferred: [] },
  language: null,
  languageKeep: true,
  dvdOrder: null,
};
type Props = {
  shows: Row[];
  selected: string[];
  mutation: UseMutationResult<unknown, Error, { path: string; data: unknown }>;
};
export function BulkEditForm({ shows, selected, mutation }: Props) {
  const selectedSet = new Set(selected);
  const [options, setOptions] = useState(initial);
  const [qualities, setQualities] = useState<{ allowed: number[]; preferred: number[] }>({
    allowed: [],
    preferred: [],
  });
  const [rootOverrides, setRootOverrides] = useState<Record<string, string>>({});
  const roots = [
    ...new Set(
      shows
        .filter((show) => selectedSet.has(slug(show)))
        .map((show) => String(record(show.config).rootDir ?? "")),
    ),
  ];
  return (
    <form
      className="panel space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        mutation.mutate({
          path: "massedit",
          data: {
            shows: selected,
            options: {
              ...options,
              qualities,
              rootDirs: roots.map((root) => ({ old: root, new: rootOverrides[root] ?? root })),
            },
          },
        });
      }}
    >
      <h2>Show settings</h2>
      <p className="muted">Unchanged values preserve each show’s current setting.</p>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {toggleFields.map((key) => (
          <label className="field" key={key}>
            {key.replace(/([A-Z])/g, " $1")}
            <select
              value={options[key] === null ? "" : String(options[key])}
              onChange={(event) =>
                setOptions({
                  ...options,
                  [key]: event.target.value === "" ? null : event.target.value === "true",
                })
              }
            >
              <option value="">Unchanged</option>
              <option value="true">Enabled</option>
              <option value="false">Disabled</option>
            </select>
          </label>
        ))}
        <label className="field">
          Default episode status
          <select
            value={String(options.defaultEpisodeStatus ?? "")}
            onChange={(event) =>
              setOptions({
                ...options,
                defaultEpisodeStatus: event.target.value ? Number(event.target.value) : null,
              })
            }
          >
            <option value="">Unchanged</option>
            <option value="3">Wanted</option>
            <option value="5">Skipped</option>
            <option value="7">Ignored</option>
            <option value="6">Archived</option>
          </select>
        </label>
        <label className="field">
          Metadata language
          <input
            value={String(options.language ?? "")}
            placeholder="Unchanged"
            onChange={(event) =>
              setOptions({
                ...options,
                language: event.target.value || null,
                languageKeep: !event.target.value,
              })
            }
          />
        </label>
      </div>
      <BulkQualityFields value={qualities} onChange={setQualities} />
      <RootDirectoryFields
        roots={roots}
        overrides={rootOverrides}
        onChange={(root, value) => setRootOverrides({ ...rootOverrides, [root]: value })}
      />
      <button type="submit" className="button" disabled={!selected.length || mutation.isPending}>
        {mutation.isPending ? "Saving…" : `Save settings for ${selected.length} shows`}
      </button>
    </form>
  );
}
