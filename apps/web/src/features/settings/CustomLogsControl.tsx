import { object } from "./configuration";

const levels = [
  [0, "Default"],
  [10, "Debug"],
  [20, "Info"],
  [30, "Warning"],
  [40, "Error"],
  [50, "Critical"],
] as const;

export function CustomLogsControl({
  id,
  value,
  onChange,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const logs = object(JSON.parse(value || "{}"));
  return (
    <fieldset id={id} aria-label="Custom log levels">
      {Object.entries(logs).map(([identifier, level]) => (
        <label className="setting-row" key={identifier}>
          <span>{identifier}</span>
          <select
            value={String(level)}
            onChange={(event) =>
              onChange(JSON.stringify({ ...logs, [identifier]: Number(event.target.value) }))
            }
          >
            {levels.map(([number, label]) => (
              <option key={number} value={number}>
                {label}
              </option>
            ))}
          </select>
        </label>
      ))}
      {!Object.keys(logs).length && <span>No custom log messages available.</span>}
    </fieldset>
  );
}
