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
        ["quality", "Quality code"],
        ["clientStatus", "Client status code"],
      ].map(([key, label]) => (
        <label className="field" key={key}>
          Filter {label}
          <input
            value={filters[key!] ?? ""}
            onChange={(event) => onChange({ ...filters, [key!]: event.target.value })}
          />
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
