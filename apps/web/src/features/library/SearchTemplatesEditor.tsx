import { queryKeys } from "../../lib/query-keys";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { errorText, json, type LibraryShow, type SearchTemplate } from "./library-data";

export function SearchTemplatesEditor({ show }: { show: LibraryShow }) {
  const client = useQueryClient();
  const [enabled, setEnabled] = useState(() => !!show.config.templates);
  const [templates, setTemplates] = useState<(SearchTemplate & { draftId: string })[]>(() =>
    (show.config.searchTemplates ?? []).map((template) => ({
      ...template,
      draftId: crypto.randomUUID(),
    })),
  );
  const save = useMutation({
    mutationFn: () =>
      api(
        `series/${show.id.slug}`,
        json("PATCH", { config: { templates: enabled, searchTemplates: templates } }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.show({ slug: show.id.slug }) }),
  });
  function update(index: number, changes: Partial<SearchTemplate>) {
    setTemplates((values) =>
      values.map((value, current) => (current === index ? { ...value, ...changes } : value)),
    );
  }
  return (
    <section className="panel">
      <h2>Search templates</h2>
      <label>
        <input
          type="checkbox"
          checked={enabled}
          onChange={(event) => setEnabled(event.target.checked)}
        />
        Enable advanced search templates
      </label>
      <p className="muted">
        Customize provider searches with Medusa patterns such as %SN (show name), %0S (season), and
        %0E (episode).
      </p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        {templates.map((template, index) => (
          <fieldset className="panel" key={template.draftId}>
            <legend>
              {template.default ? "Generated template" : "Custom template"} {index + 1}
            </legend>
            <div className="form-grid">
              <label className="field">
                Title
                <input
                  value={template.title}
                  required
                  onChange={(event) => update(index, { title: event.target.value })}
                />
              </label>
              <label className="field">
                Search pattern
                <input
                  value={template.template}
                  required
                  onChange={(event) => update(index, { template: event.target.value })}
                />
              </label>
              <label className="field">
                Season
                <input
                  type="number"
                  value={template.season}
                  min={-1}
                  onChange={(event) =>
                    update(index, {
                      season: event.target.value === "" ? 0 : Number(event.target.value),
                    })
                  }
                />
              </label>
            </div>
            <label>
              <input
                type="checkbox"
                checked={!!template.enabled}
                onChange={(event) => update(index, { enabled: event.target.checked })}
              />
              Enabled
            </label>
            <label>
              <input
                type="checkbox"
                checked={!!template.seasonSearch}
                onChange={(event) => update(index, { seasonSearch: event.target.checked })}
              />
              Season-pack search
            </label>
            {!template.default && (
              <button
                className="button secondary"
                type="button"
                onClick={() =>
                  setTemplates((values) => values.filter((_, current) => current !== index))
                }
              >
                Remove template
              </button>
            )}
          </fieldset>
        ))}
        <div className="toolbar">
          <button
            className="button secondary"
            type="button"
            onClick={() =>
              setTemplates((values) => [
                ...values,
                {
                  id: null,
                  draftId: crypto.randomUUID(),
                  title: show.title,
                  template: "%SN.S%0SE%0E",
                  season: -1,
                  enabled: true,
                  default: false,
                  seasonSearch: false,
                },
              ])
            }
          >
            Add custom template
          </button>
          <button className="button" type="submit" disabled={save.isPending}>
            Save search templates
          </button>
        </div>
        {save.error && (
          <p className="error" role="alert">
            {errorText(save.error)}
          </p>
        )}
        {save.isSuccess && <output className="success">Search templates saved.</output>}
      </form>
    </section>
  );
}
