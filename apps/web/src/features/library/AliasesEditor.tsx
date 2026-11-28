import { queryKeys } from "../../lib/query-keys";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { errorText, json } from "./library-data";

interface Alias {
  id: number;
  name: string;
  season: number | null;
  type: string | null;
}
export function AliasesEditor({ slug }: { slug: string }) {
  const client = useQueryClient();
  const aliases = useQuery({
    queryKey: queryKeys.aliases({ slug }),
    queryFn: () => api<Alias[]>(`alias?series=${encodeURIComponent(slug)}&limit=1000`),
  });
  const update = useMutation({
    mutationFn: (value: { name: string; season: number } | number) =>
      typeof value === "number"
        ? api(`alias/${value}`, { method: "DELETE" })
        : api("alias", json("POST", { ...value, series: slug, type: "local" })),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.aliases({ slug }) }),
  });
  const form = useForm({
    defaultValues: { name: "", season: -1 },
    validators: {
      onChange: z.object({ name: z.string().min(1), season: z.number().int().min(-1) }),
    },
    onSubmit: async ({ value }) => {
      await update.mutateAsync(value);
      form.reset();
    },
  });
  return (
    <section className="panel">
      <h2>Alternate show names</h2>
      <p className="muted">
        Use scene aliases to match releases that use another title. Season −1 applies to all
        seasons.
      </p>
      <form
        className="toolbar"
        onSubmit={(event) => {
          event.preventDefault();
          void form.handleSubmit();
        }}
      >
        <form.Field name="name">
          {(field) => (
            <label className="field">
              Alternate title
              <input
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                required
              />
            </label>
          )}
        </form.Field>
        <form.Field name="season">
          {(field) => (
            <label className="field">
              Season
              <input
                type="number"
                min={-1}
                value={field.state.value}
                onChange={(event) =>
                  field.handleChange(event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </label>
          )}
        </form.Field>
        <button type="submit" className="button" disabled={update.isPending}>
          Add alias
        </button>
      </form>
      {(aliases.error || update.error) && (
        <p role="alert" className="error">
          {errorText(aliases.error || update.error)}
        </p>
      )}
      <ul className="result-list">
        {aliases.data?.map((alias) => (
          <li className="toolbar" key={alias.id}>
            <span>
              {alias.name} · {alias.season === null ? "All seasons" : `Season ${alias.season}`} ·{" "}
              {alias.type === "local" ? "Custom" : "Automatic"}
            </span>
            {alias.type === "local" && (
              <button
                className="button secondary"
                type="button"
                disabled={update.isPending}
                onClick={() => update.mutate(alias.id)}
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
