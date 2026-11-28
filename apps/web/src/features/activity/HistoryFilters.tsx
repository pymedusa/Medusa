import { useState } from "react";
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
  const [sizeDraft, setSizeDraft] = useState(filters.size ?? "");
  const validSize = sizeDraft === "" || /^\s*[<>]\s*\d+\s*$/.test(sizeDraft);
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
      ].map(([key, label]) => (
        <label className="field" key={key}>
          Filter {label}
          <input
            value={filters[key!] ?? ""}
            onChange={(event) => onChange({ ...filters, [key!]: event.target.value })}
          />
        </label>
      ))}
      <label className="field">
        Filter Size (MB, e.g. &gt; 100)
        <input
          aria-invalid={!validSize}
          value={sizeDraft}
          onChange={(event) => {
            const value = event.target.value;
            setSizeDraft(value);
            const match = /^\s*([<>])\s*(\d+)\s*$/.exec(value);
            if (!value || match)
              onChange({ ...filters, size: match ? `${match[1]} ${match[2]}` : "" });
          }}
        />
        {!validSize && <span className="error">Use &lt; or &gt; followed by a size in MB.</span>}
      </label>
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
