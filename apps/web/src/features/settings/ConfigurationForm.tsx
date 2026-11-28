import { useMemo, useState } from "react";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import {
  changedPatch,
  choices,
  displayName,
  fieldKey,
  formSchema,
  getPath,
  initialValues,
  type ConfigObject,
  type FieldSpec,
} from "./configuration";

export function ConfigurationForm({
  specs,
  data,
  title = "Settings",
  onSave,
}: {
  specs: FieldSpec[];
  data: ConfigObject;
  title?: string;
  onSave?: (patch: ConfigObject) => Promise<unknown>;
}) {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState("");
  const [validationError, setValidationError] = useState("");
  const initial = useMemo(() => initialValues(specs, data), [specs, data]);
  const save = useMutation({
    mutationFn: (patch: ConfigObject) =>
      onSave
        ? onSave(patch)
        : api<ConfigObject>("config/main", { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["configuration"] });
      await queryClient.invalidateQueries({ queryKey: ["providers"] });
    },
  });
  const form = useForm({
    defaultValues: initial,
    validators: { onSubmit: formSchema },
    onSubmit: async ({ value }) => {
      setValidationError("");
      try {
        const patch = changedPatch(specs, value, initial, data);
        if (Object.keys(patch).length) await save.mutateAsync(patch);
      } catch (error) {
        setValidationError(error instanceof Error ? error.message : "Unable to save settings.");
      }
    },
  });
  const groups = new Map<string, FieldSpec[]>();
  for (const spec of specs) {
    if (!`${spec.label} ${spec.group} ${spec.hint}`.toLowerCase().includes(filter.toLowerCase()))
      continue;
    groups.set(spec.group, [...(groups.get(spec.group) ?? []), spec]);
  }
  return (
    <form
      className="settings-form"
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      <div className="toolbar">
        <label className="field">
          Find a setting
          <input
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            placeholder="Search labels and descriptions"
          />
        </label>
        <button className="button" type="submit" disabled={save.isPending}>
          {save.isPending ? "Saving…" : `Save ${title.toLowerCase()}`}
        </button>
      </div>
      {validationError && (
        <p className="error" role="alert">
          {validationError}
        </p>
      )}
      {save.isSuccess && !validationError && <output className="success">Settings saved.</output>}
      {[...groups.entries()].map(([group, groupFields]) => (
        <fieldset className="panel" key={group}>
          <legend>{displayName(group)}</legend>
          <div className="settings-grid">
            {groupFields.map((spec) => (
              <form.Field key={spec.path} name={`fields.${fieldKey(spec.path)}`}>
                {(field) => {
                  const id = `setting-${fieldKey(spec.path)}`;
                  const secret = /password|api.?key|token|secret|passkey|\.pass$|\.pin$/i.test(
                    spec.path,
                  );
                  const options =
                    choices[spec.path] ??
                    spec.options?.map((value) => ({ value, label: displayName(value) }));
                  const value = field.state.value;
                  return (
                    <div className="field" key={spec.path}>
                      {spec.type === "boolean" ? (
                        <label htmlFor={id}>
                          <input
                            id={id}
                            type="checkbox"
                            checked={Boolean(value)}
                            onChange={(event) => field.handleChange(event.target.checked)}
                            onBlur={field.handleBlur}
                          />{" "}
                          {spec.label}
                        </label>
                      ) : (
                        <>
                          <label htmlFor={id}>{spec.label}</label>
                          {options ? (
                            <select
                              id={id}
                              value={String(value)}
                              onChange={(event) => field.handleChange(event.target.value)}
                              onBlur={field.handleBlur}
                            >
                              {!options.some((option) => option.value === String(value)) && (
                                <option value={String(value)}>{String(value) || "Not set"}</option>
                              )}
                              {options.map((option) => (
                                <option key={option.value} value={option.value}>
                                  {option.label}
                                </option>
                              ))}
                            </select>
                          ) : spec.type === "list" ? (
                            <textarea
                              id={id}
                              rows={3}
                              value={String(value)}
                              onChange={(event) => field.handleChange(event.target.value)}
                              onBlur={field.handleBlur}
                              aria-describedby={`${id}-hint`}
                            />
                          ) : (
                            <input
                              id={id}
                              type={
                                secret
                                  ? "password"
                                  : spec.type === "integer" || spec.type === "number"
                                    ? "number"
                                    : "text"
                              }
                              step={spec.type === "integer" ? 1 : "any"}
                              value={String(value)}
                              onChange={(event) => field.handleChange(event.target.value)}
                              onBlur={field.handleBlur}
                              autoComplete={secret ? "new-password" : "off"}
                              aria-describedby={`${id}-hint`}
                            />
                          )}
                        </>
                      )}
                      <small id={`${id}-hint`} className="muted">
                        {spec.hint ||
                          (spec.type === "list" ? "One item per line, in priority order." : "")}
                        {getPath(data, spec.path) === undefined
                          ? " This option has not been configured yet."
                          : ""}
                      </small>
                    </div>
                  );
                }}
              </form.Field>
            ))}
          </div>
        </fieldset>
      ))}
      {!groups.size && <p className="muted">No settings match your search.</p>}
      <button className="button" type="submit" disabled={save.isPending}>
        {save.isPending ? "Saving…" : "Save changes"}
      </button>
    </form>
  );
}
