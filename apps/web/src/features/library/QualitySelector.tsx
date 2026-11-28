import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";

interface QualityConstants {
  qualities: { values: { value: number; name: string }[] };
}
export function QualitySelector({
  label,
  values,
  onChange,
}: {
  label: string;
  values: number[];
  onChange: (values: number[]) => void;
}) {
  const options = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () => api<QualityConstants>("config/main/consts"),
  });
  return (
    <fieldset className="field">
      <legend>{label}</legend>
      {options.isPending ? (
        <p>Loading qualities…</p>
      ) : (
        <div className="checkbox-grid">
          {options.data?.qualities.values.map((option) => (
            <label key={option.value}>
              <input
                type="checkbox"
                checked={values.includes(option.value)}
                onChange={(event) =>
                  onChange(
                    event.target.checked
                      ? [...values, option.value]
                      : values.filter((value) => value !== option.value),
                  )
                }
              />
              {option.name}
            </label>
          ))}
        </div>
      )}
      {options.error && (
        <p role="alert">Unable to load qualities. Refresh this page to try again.</p>
      )}
    </fieldset>
  );
}
