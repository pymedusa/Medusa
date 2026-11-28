import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { getPath, object, type ConfigObject } from "./configuration";

export function LibraryDefaults({
  config,
  constants,
}: {
  config: ConfigObject;
  constants: unknown;
}) {
  const roots = Array.isArray(config.rootDirs) ? config.rootDirs : [];
  const qualities = object(object(constants).qualities).values;
  const options = Array.isArray(qualities)
    ? qualities.map(object).filter((item) => Number(item.value) > 0 && Number(item.value) < 65536)
    : [];
  const current = Number(getPath(config, "showDefaults.quality") ?? 0);
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: (patch: ConfigObject) =>
      api("config/main", { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["configuration"] }),
  });
  const form = useForm({
    defaultValues: {
      roots: roots.slice(1).map(String).join("\n"),
      defaultRoot: Number(roots[0] ?? 0),
      allowed: options
        .filter((item) => ((current % 65536) & Number(item.value)) !== 0)
        .map((item) => Number(item.value)),
      preferred: options
        .filter((item) => (Math.floor(current / 65536) & Number(item.value)) !== 0)
        .map((item) => Number(item.value)),
    },
    validators: {
      onSubmit: z.object({
        roots: z.string(),
        defaultRoot: z.number().int().min(0),
        allowed: z.array(z.number()),
        preferred: z.array(z.number()),
      }),
    },
    onSubmit: async ({ value }) => {
      const paths = value.roots
        .split("\n")
        .map((path) => path.trim())
        .filter(Boolean);
      await save.mutateAsync({
        rootDirs: paths.length ? [Math.min(value.defaultRoot, paths.length - 1), ...paths] : [],
        showDefaults: {
          quality:
            value.allowed.reduce((mask, quality) => mask | quality, 0) +
            value.preferred.reduce((mask, quality) => mask | quality, 0) * 65536,
        },
      });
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
      <h2>Library folders and default quality</h2>
      <form.Field name="roots">
        {(field) => (
          <label className="field">
            Library root folders
            <textarea
              rows={4}
              value={field.state.value}
              onChange={(event) => field.handleChange(event.target.value)}
            />
            <small className="muted">
              One server folder path per line. Existing shows keep their current folders.
            </small>
          </label>
        )}
      </form.Field>
      <form.Subscribe selector={(state) => state.values.roots}>
        {(rootText) => (
          <form.Field name="defaultRoot">
            {(field) => (
              <label className="field">
                Default folder
                <select
                  value={field.state.value}
                  onChange={(event) => field.handleChange(Number(event.target.value))}
                >
                  {rootText
                    .split("\n")
                    .map((path) => path.trim())
                    .filter(Boolean)
                    .map((path, index) => (
                      <option key={path} value={index}>
                        {path}
                      </option>
                    ))}
                </select>
              </label>
            )}
          </form.Field>
        )}
      </form.Subscribe>
      <div className="settings-grid">
        {(["allowed", "preferred"] as const).map((kind) => (
          <fieldset key={kind}>
            <legend>
              {kind === "allowed" ? "Allowed download qualities" : "Preferred upgrade qualities"}
            </legend>
            <form.Field name={kind}>
              {(field) => (
                <div>
                  {options.map((option) => (
                    <label className="field" key={Number(option.value)}>
                      <input
                        type="checkbox"
                        checked={field.state.value.includes(Number(option.value))}
                        onChange={(event) =>
                          field.handleChange(
                            event.target.checked
                              ? [...field.state.value, Number(option.value)]
                              : field.state.value.filter((value) => value !== Number(option.value)),
                          )
                        }
                      />
                      {String(option.name)}
                    </label>
                  ))}
                </div>
              )}
            </form.Field>
          </fieldset>
        ))}
      </div>
      <button className="button" type="submit" disabled={save.isPending}>
        Save library defaults
      </button>
      {save.isError && (
        <p className="error" role="alert">
          {save.error.message}
        </p>
      )}
      {save.isSuccess && <output className="success">Library defaults saved.</output>}
    </form>
  );
}
