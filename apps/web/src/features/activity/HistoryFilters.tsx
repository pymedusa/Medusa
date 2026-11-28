import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
type Choice = { value: number; name: string };
type Props = {
  filters: Record<string, string>;
  onChange: (value: Record<string, string>) => void;
  downloads: boolean;
  pageSize: number;
  onPageSizeChange: (value: number) => void;
};
export function HistoryFilters({
  filters,
  onChange,
  downloads,
  pageSize,
  onPageSizeChange,
}: Props) {
  const constants = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities?: { values: Choice[] }; clientStatuses?: Choice[]; statuses?: Choice[] }>(
        "config/consts",
      ),
  });
  return (
    <div className="toolbar">
      <label className="field">
        Rows per page
        <select value={pageSize} onChange={(event) => onPageSizeChange(Number(event.target.value))}>
          {[25, 50, 100, 250, 500, 1000].map((value) => (
            <option key={value}>{value}</option>
          ))}
        </select>
      </label>
      {[
        ["resource", "Release"],
        ["providerId", "Provider"],
        ["size", "Size (MB, e.g. > 100)"],
      ].map(([key, label]) => (
        <label className="field" key={key}>
          Filter {label}
          <input
            value={filters[key!] ?? ""}
            onChange={(event) => onChange({ ...filters, [key!]: event.target.value })}
          />
        </label>
      ))}
      {[
        { key: "quality", label: "Quality", options: constants.data?.qualities?.values ?? [] },
        {
          key: "clientStatus",
          label: "Client status",
          options: constants.data?.clientStatuses ?? [],
        },
      ].map(({ key, label, options }) => (
        <label className="field" key={key}>
          Filter {label}
          <select
            value={filters[key] ?? ""}
            onChange={(event) => onChange({ ...filters, [key]: event.target.value })}
          >
            <option value="">All</option>
            {options.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.name}
              </option>
            ))}
          </select>
        </label>
      ))}
      {!downloads && (
        <label className="field">
          Filter action
          <select
            value={filters.statusName ?? ""}
            onChange={(event) => onChange({ ...filters, statusName: event.target.value })}
          >
            <option value="">All actions</option>
            {[
              [2, "Snatched"],
              [9, "Snatched (Proper)"],
              [12, "Snatched (Best)"],
              [4, "Downloaded"],
              [6, "Archived"],
              [10, "Subtitled"],
              [11, "Failed"],
            ].map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}
