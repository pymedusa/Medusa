import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { message, record, rows, text } from "../activity/data";
import type { Row } from "../activity/data";
type Props = {
  value: { allowed: number[]; preferred: number[] };
  onChange: (value: { allowed: number[]; preferred: number[] }) => void;
};
export function BulkQualityFields({ value, onChange }: Props) {
  const query = useQuery({
    queryKey: ["configuration-constants"],
    queryFn: () => api<Row>("config/consts"),
    staleTime: Infinity,
  });
  const choices = rows(record(query.data?.qualities).values);
  return (
    <fieldset className="space-y-3">
      <legend>Quality profile</legend>
      <p className="muted">
        Leave both lists empty to preserve existing profiles. Select multiple qualities with Ctrl or
        Command.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        {(["allowed", "preferred"] as const).map((kind) => (
          <label className="field" key={kind}>
            {kind === "allowed" ? "Allowed qualities" : "Preferred upgrades"}
            <select
              multiple
              size={6}
              value={value[kind].map(String)}
              onChange={(event) =>
                onChange({
                  ...value,
                  [kind]: Array.from(event.target.selectedOptions, (option) =>
                    Number(option.value),
                  ),
                })
              }
            >
              {choices.map((quality) => (
                <option key={text(quality.value)} value={text(quality.value)}>
                  {text(quality.name)}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
    </fieldset>
  );
}
