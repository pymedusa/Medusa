import { useState } from "react";
const fields: Record<string, string> = {
  Show: "title",
  "Next Ep": "nextAirDate",
  "Prev Ep": "prevAirDate",
  Network: "network",
  Indexer: "indexer",
  Quality: "config.qualities",
  Downloads: "stats.tooltip.percentage",
  Size: "stats.episodes.size",
  Status: "status",
};
function readCookie(key: string): unknown {
  const encoded = encodeURIComponent(key);
  const value = document.cookie
    .split("; ")
    .find((cookie) => cookie.startsWith(`${encoded}=`))
    ?.slice(encoded.length + 1);
  if (!value) return null;
  try {
    return JSON.parse(decodeURIComponent(value));
  } catch {
    return null;
  }
}
function saveCookie(key: string, value: unknown) {
  document.cookie = `${encodeURIComponent(key)}=${encodeURIComponent(JSON.stringify(value))}; path=/; max-age=31536000; SameSite=Lax`;
}
export function useLibraryTable(layout: string, columns: string[]) {
  const prefix = `home-${layout === "small" ? "small-poster" : layout}`;
  const [hidden, setHidden] = useState(() =>
    columns.filter((column) => readCookie(`${prefix}-${column}`) === true),
  );
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [sort, setSort] = useState(() => {
    const saved = readCookie(`${prefix}-sort-field`);
    const order = readCookie(`${prefix}-sort-type`);
    return {
      key:
        Object.entries(fields).find(
          ([, field]) => field === (Array.isArray(saved) ? saved[0] : "title"),
        )?.[0] ?? "Show",
      direction: Array.isArray(order) && order[0] === "desc" ? -1 : 1,
    };
  });
  return {
    hidden,
    filters,
    sort,
    setFilter: (column: string, value: string) =>
      setFilters((previous) => ({ ...previous, [column]: value })),
    toggleColumn: (column: string) => {
      const next = hidden.includes(column)
        ? hidden.filter((entry) => entry !== column)
        : [...hidden, column];
      setHidden(next);
      saveCookie(`${prefix}-${column}`, next.includes(column));
    },
    sortBy: (column: string) => {
      const next = { key: column, direction: sort.key === column ? -sort.direction : 1 };
      setSort(next);
      saveCookie(`${prefix}-sort-field`, [fields[column] ?? column]);
      saveCookie(`${prefix}-sort-type`, [next.direction === 1 ? "asc" : "desc"]);
    },
  };
}
