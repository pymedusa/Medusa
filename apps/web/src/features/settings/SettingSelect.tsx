import type { SettingOption } from "./setting-options";

export function SettingSelect({
  id,
  label,
  value,
  onChange,
  onBlur,
  options,
  loading = false,
}: {
  id: string;
  label: string;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
  options: SettingOption[];
  loading?: boolean;
}) {
  return (
    <select
      id={id}
      aria-label={label}
      aria-describedby={`${id}-hint`}
      aria-busy={loading}
      value={String(value)}
      onChange={(event) => onChange(event.target.value)}
      onBlur={onBlur}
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
  );
}
