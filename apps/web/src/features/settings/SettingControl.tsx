import { fieldKey, type FieldSpec } from "./configuration";
import { SettingInput } from "./SettingInput";
export function SettingControl({
  spec,
  value,
  onChange,
  onBlur,
}: {
  spec: FieldSpec;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
}) {
  const id = spec.id ?? `setting-${fieldKey(spec.path)}`;
  const labelFor = spec.path === "rootDirs" ? `${id}-add` : id;
  return (
    <div className="setting-row">
      <label className="control-label" htmlFor={labelFor}>
        {spec.label}
      </label>
      <div className="setting-content">
        <SettingInput id={id} spec={spec} value={value} onChange={onChange} onBlur={onBlur} />
        <p id={`${id}-hint`} className="setting-explanation">
          {spec.hint || (spec.type === "list" ? "One item per line, in priority order." : "")}
        </p>
      </div>
    </div>
  );
}
