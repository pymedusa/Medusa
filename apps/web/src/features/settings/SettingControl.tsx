import { hasSettingListOptions } from "./setting-list-options";
import type { SettingOptionContext } from "./setting-options";
import { fieldKey, type FieldSpec } from "./configuration";
import { SettingInput } from "./SettingInput";
export function SettingControl({
  spec,
  value,
  onChange,
  onBlur,
  optionContext,
  hidden = false,
}: {
  spec: FieldSpec;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
  optionContext?: SettingOptionContext;
  hidden?: boolean;
}) {
  const id = (spec.id ?? `setting-${fieldKey(spec.path)}`).replace(/\s+/g, "-");
  const labelFor = spec.path === "rootDirs" ? `${id}-add` : id;
  return (
    <div className="setting-row" hidden={hidden}>
      {spec.path === "logs.custom" ? (
        <span className="control-label">{spec.label}</span>
      ) : (
        <label className="control-label" htmlFor={labelFor}>
          {spec.label}
        </label>
      )}
      <div className="setting-content">
        <SettingInput
          id={id}
          spec={spec}
          value={value}
          onChange={onChange}
          onBlur={onBlur}
          optionContext={optionContext}
        />
        <p id={`${id}-hint`} className="setting-explanation">
          {spec.hint ||
            (spec.type === "list" && !hasSettingListOptions(spec.path)
              ? "One item per line, in priority order."
              : "")}
        </p>
      </div>
    </div>
  );
}
