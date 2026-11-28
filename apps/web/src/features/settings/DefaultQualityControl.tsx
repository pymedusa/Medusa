import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
type Quality = { value: number; name: string };
export function DefaultQualityControl({
  value,
  onChange,
  id,
}: {
  value: string;
  onChange: (value: string) => void;
  id: string;
}) {
  const query = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () => api<{ qualities: { values: Quality[]; presets: Quality[] } }>("config/consts"),
  });
  const combined = Number(value) || 0;
  const allowed = combined % 65536;
  const preferred = Math.floor(combined / 65536);
  return (
    <div>
      <select
        id={id}
        aria-label="Default quality"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {!query.data?.qualities.presets.some((option) => option.value === combined) && (
          <option value={value}>Custom</option>
        )}
        {query.data?.qualities.presets.map((option) => (
          <option key={option.value} value={option.value}>
            {option.name}
          </option>
        ))}
      </select>
      <details>
        <summary>Custom quality</summary>
        {(["allowed", "preferred"] as const).map((kind) => (
          <fieldset key={kind}>
            <legend>{kind === "allowed" ? "Allowed" : "Preferred"}</legend>
            {query.data?.qualities.values
              .filter((option) => option.value > 0 && option.value < 65536)
              .map((option) => (
                <label key={option.value}>
                  <input
                    type="checkbox"
                    checked={Boolean((kind === "allowed" ? allowed : preferred) & option.value)}
                    onChange={(event) => {
                      const before = kind === "allowed" ? allowed : preferred;
                      const mask = event.target.checked
                        ? before | option.value
                        : before & ~option.value;
                      onChange(
                        String(
                          kind === "allowed" ? mask + preferred * 65536 : allowed + mask * 65536,
                        ),
                      );
                    }}
                  />
                  {option.name}
                </label>
              ))}
          </fieldset>
        ))}
      </details>
      {query.isError && (
        <p className="error" role="alert">
          {query.error.message}
        </p>
      )}
    </div>
  );
}
