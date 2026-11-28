import { numericSettingLimits } from "./setting-limits";
import type { FieldSpec } from "./configuration";

export function SettingTextInput({
  id,
  spec,
  value,
  onChange,
  onBlur,
}: {
  id: string;
  spec: FieldSpec;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
}) {
  const limits = numericSettingLimits(spec);
  const secret =
    spec.secret ?? /password|api.?key|token|secret|passkey|\.pass$|\.pin$/i.test(spec.path);
  const type = secret ? "password" : ["integer", "number"].includes(spec.type) ? "number" : "text";
  return (
    <input
      id={id}
      type={type}
      readOnly={spec.readOnly}
      aria-label={spec.label}
      min={limits.min}
      max={limits.max}
      step={limits.step ?? (spec.type === "integer" ? 1 : "any")}
      value={String(value)}
      onChange={(event) => onChange(event.target.value)}
      onBlur={onBlur}
      autoComplete={secret ? "new-password" : "off"}
      aria-describedby={`${id}-hint`}
    />
  );
}
