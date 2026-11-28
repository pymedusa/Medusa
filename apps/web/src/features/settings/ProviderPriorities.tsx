import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { object, type ConfigObject } from "./configuration";
export function ProviderPriorities({ providers }: { providers: ConfigObject[] }) {
  const [draft, setDraft] = useState<ConfigObject[] | null>(null);
  const rows = draft ?? providers;
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      api("providers", { method: "POST", body: JSON.stringify({ providers: rows }) }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["providers"] });
      setDraft(null);
    },
  });
  const move = (index: number, delta: number) => {
    const next = [...rows];
    const row = next.splice(index, 1)[0];
    if (row) next.splice(index + delta, 0, row);
    setDraft(next);
  };
  return (
    <section className="component-group">
      <div className="component-group-desc">
        <h3>Provider Priorities</h3>
        <p>Check off and reorder the providers you want to use.</p>
      </div>
      <div className="component-group-list">
        <ol className="provider-list">
          {rows.map((row, index) => (
            <li key={String(row.id)}>
              <label>
                <input
                  type="checkbox"
                  checked={Boolean(object(row.config).enabled)}
                  onChange={(event) =>
                    setDraft(
                      rows.map((item) =>
                        item.id === row.id
                          ? {
                              ...item,
                              config: { ...object(item.config), enabled: event.target.checked },
                            }
                          : item,
                      ),
                    )
                  }
                />
                {String(row.name)}
              </label>
              <div className="toolbar">
                <button
                  type="button"
                  className="button secondary"
                  aria-label={`Move ${String(row.name)} earlier`}
                  disabled={index === 0}
                  onClick={() => move(index, -1)}
                >
                  Up
                </button>
                <button
                  type="button"
                  className="button secondary"
                  aria-label={`Move ${String(row.name)} later`}
                  disabled={index === rows.length - 1}
                  onClick={() => move(index, 1)}
                >
                  Down
                </button>
              </div>
            </li>
          ))}
        </ol>
        <button
          type="button"
          className="button config_submitter"
          disabled={save.isPending}
          onClick={() => save.mutate()}
        >
          Save Changes
        </button>
        {save.isError && (
          <p className="error" role="alert">
            {save.error.message}
          </p>
        )}
        {save.isSuccess && <output>Provider preferences saved.</output>}
      </div>
    </section>
  );
}
