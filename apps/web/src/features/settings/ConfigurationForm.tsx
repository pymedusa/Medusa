import { presentSetting } from "./setting-presentation";
import { isSettingVisible } from "./setting-visibility";
import { numericSettingLimits } from "./setting-limits";
import { settingOptionDependency } from "./setting-options";
import { useMemo, useState, type ReactNode } from "react";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import {
  changedPatch,
  fieldKey,
  getPath,
  formSchema,
  initialValues,
  mergePatch,
  setPath,
  type ConfigObject,
  type FieldSpec,
} from "./configuration";
import { SettingControl } from "./SettingControl";
import descriptions from "./group-descriptions.json";

export function ConfigurationForm({
  specs,
  data,
  title = "Settings",
  onSave,
  renderExtra,
}: {
  specs: FieldSpec[];
  data: ConfigObject;
  title?: string;
  onSave?: (patch: ConfigObject) => Promise<unknown>;
  renderExtra?: (draft: ConfigObject) => ReactNode;
}) {
  const queryClient = useQueryClient();
  const [validationError, setValidationError] = useState("");
  const initial = useMemo(() => initialValues(specs, data), [specs, data]);
  const save = useMutation({
    mutationFn: (patch: ConfigObject) =>
      onSave
        ? onSave(patch)
        : api<ConfigObject>("config/main", { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: (_result, patch) => refreshConfiguration(queryClient, patch),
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
  for (const spec of [...specs].sort(
    (a, b) => (a.groupOrder ?? 0) - (b.groupOrder ?? 0) || (a.order ?? 10000) - (b.order ?? 10000),
  ))
    groups.set(spec.group, [
      ...(groups.get(spec.group) ?? []),
      { ...spec, ...numericSettingLimits(spec, data) },
    ]);
  const groupDescriptions: Record<string, string> = descriptions;
  return (
    <form
      className="settings-form"
      aria-label={title}
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      {validationError && (
        <p className="error" role="alert">
          {validationError}
        </p>
      )}
      {save.isSuccess && !validationError && <output className="success">Settings saved.</output>}
      <form.Subscribe selector={(state) => state.values.fields}>
        {(draft) => {
          const read = (path: string) => draft[fieldKey(path)] ?? getPath(data, path);
          return [...groups.entries()].map(([group, groupFields]) => (
            <section className="component-group" key={group}>
              <div className="component-group-desc">
                <h3>{group}</h3>
                {groupDescriptions[group] && <p>{groupDescriptions[group]}</p>}
              </div>
              <fieldset className="component-group-list">
                <legend className="sr-only">{group}</legend>
                {groupFields.map((spec) => {
                  const dependency = settingOptionDependency(spec.path);
                  return (
                    <form.Field key={spec.path} name={`fields.${fieldKey(spec.path)}`}>
                      {(field) => (
                        <SettingControl
                          spec={presentSetting(spec, read)}
                          hidden={!isSettingVisible(spec, read)}
                          value={field.state.value}
                          onChange={field.handleChange}
                          onBlur={field.handleBlur}
                          optionContext={
                            dependency ? { [dependency]: draft[fieldKey(dependency)] } : undefined
                          }
                        />
                      )}
                    </form.Field>
                  );
                })}
                <button className="button config_submitter" type="submit" disabled={save.isPending}>
                  {save.isPending ? "Saving…" : "Save Changes"}
                </button>
              </fieldset>
            </section>
          ));
        }}
      </form.Subscribe>
      {renderExtra && (
        <form.Subscribe selector={(state) => state.values}>
          {(value) => {
            const draft: ConfigObject = {};
            for (const spec of specs) setPath(draft, spec.path, value.fields[fieldKey(spec.path)]);
            return renderExtra(mergePatch(data, draft));
          }}
        </form.Subscribe>
      )}
    </form>
  );
}
