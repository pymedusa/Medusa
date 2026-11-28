import { useConfiguration } from "./useConfiguration";
import { settingListOptions } from "./setting-list-options";
import type { FieldSpec } from "./configuration";

export function SettingMultiSelect({
  id,
  spec,
  value,
  onChange,
  onBlur,
}: {
  id: string;
  spec: FieldSpec;
  value: string;
  onChange: (value: string) => void;
  onBlur: () => void;
}) {
  const query = useConfiguration();
  const options = settingListOptions(spec.path, query.data ?? {});
  const selected = value.split("\n").filter(Boolean);
  const unknown = selected.filter((item) => !options.some((option) => option.value === item));
  return (
    <div>
      <select
        id={id}
        multiple
        size={Math.min(6, Math.max(3, options.length + unknown.length))}
        aria-label={spec.label}
        aria-describedby={`${id}-hint`}
        aria-busy={query.isPending}
        value={selected}
        onBlur={onBlur}
        onChange={(event) =>
          onChange([...event.target.selectedOptions].map((option) => option.value).join("\n"))
        }
      >
        {unknown.map((item) => (
          <option key={item} value={item}>
            {item} (currently saved)
          </option>
        ))}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      {query.isError && (
        <p role="alert" className="error">
          {query.error.message}
        </p>
      )}
      <small>Select the entries to use. Hold Ctrl or Command to select more than one.</small>
    </div>
  );
}
