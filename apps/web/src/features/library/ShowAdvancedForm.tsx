import { queryKeys } from "../../lib/query-keys";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { errorText, json, type LibraryShow } from "./library-data";

const schema = z.object({
  defaultEpisodeStatus: z.string(),
  airdateOffset: z.number().int(),
  showLists: z.string(),
  blacklist: z.string(),
  whitelist: z.string(),
  requiredWordsExclude: z.boolean(),
  ignoredWordsExclude: z.boolean(),
});
const words = (value: string) =>
  value
    .split(",")
    .map((word) => word.trim())
    .filter(Boolean);
export function ShowAdvancedForm({ show }: { show: LibraryShow }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (values: z.infer<typeof schema>) =>
      api(
        `series/${show.id.slug}`,
        json("PATCH", {
          config: {
            defaultEpisodeStatus: values.defaultEpisodeStatus,
            airdateOffset: values.airdateOffset,
            showLists: words(values.showLists),
            release: {
              blacklist: words(values.blacklist),
              whitelist: words(values.whitelist),
              requiredWordsExclude: values.requiredWordsExclude,
              ignoredWordsExclude: values.ignoredWordsExclude,
            },
          },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.show({ slug: show.id.slug }) }),
  });
  const form = useForm({
    defaultValues: {
      defaultEpisodeStatus: show.config.defaultEpisodeStatus ?? "Skipped",
      airdateOffset: Number(show.config.airdateOffset ?? 0),
      showLists: Array.isArray(show.config.showLists) ? show.config.showLists.join(", ") : "",
      blacklist: show.config.release?.blacklist?.join(", ") ?? "",
      whitelist: show.config.release?.whitelist?.join(", ") ?? "",
      requiredWordsExclude: !!show.config.release?.requiredWordsExclude,
      ignoredWordsExclude: !!show.config.release?.ignoredWordsExclude,
    },
    validators: { onChange: schema },
    onSubmit: async ({ value }) => {
      await save.mutateAsync(value);
    },
  });
  return (
    <form
      className="panel"
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      <h2>Advanced show settings</h2>
      <div className="form-grid">
        <form.Field name="defaultEpisodeStatus">
          {(field) => (
            <label className="field">
              Future episode status
              <select
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
              >
                {["Wanted", "Skipped", "Ignored", "Archived"].map((status) => (
                  <option key={status}>{status}</option>
                ))}
              </select>
            </label>
          )}
        </form.Field>
        <form.Field name="airdateOffset">
          {(field) => (
            <label className="field">
              Air-date offset (days)
              <input
                type="number"
                value={field.state.value}
                onChange={(event) =>
                  field.handleChange(event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </label>
          )}
        </form.Field>
        {(["showLists", "blacklist", "whitelist"] as const).map((name) => (
          <form.Field name={name} key={name}>
            {(field) => (
              <label className="field">
                {
                  {
                    showLists: "Show lists",
                    blacklist: "Blocked anime release groups",
                    whitelist: "Allowed anime release groups",
                  }[name]
                }
                <input
                  value={field.state.value}
                  onChange={(event) => field.handleChange(event.target.value)}
                />
                <span className="muted">Separate entries with commas.</span>
              </label>
            )}
          </form.Field>
        ))}
      </div>
      <fieldset className="checkbox-grid">
        <legend>Global release word rules</legend>
        {(["requiredWordsExclude", "ignoredWordsExclude"] as const).map((name) => (
          <form.Field key={name} name={name}>
            {(field) => (
              <label>
                <input
                  type="checkbox"
                  checked={field.state.value}
                  onChange={(event) => field.handleChange(event.target.checked)}
                />
                {name === "requiredWordsExclude"
                  ? "Exclude global required words"
                  : "Exclude global ignored words"}
              </label>
            )}
          </form.Field>
        ))}
      </fieldset>
      {save.error && (
        <p role="alert" className="error">
          {errorText(save.error)}
        </p>
      )}
      {save.isSuccess && <output className="success">Advanced settings saved.</output>}
      <button type="submit" className="button" disabled={save.isPending}>
        Save advanced settings
      </button>
    </form>
  );
}
