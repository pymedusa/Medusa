const dateFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});
export type Row = Record<string, unknown>;
export function record(value: unknown): Row {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Row) : {};
}
export function rows(value: unknown): Row[] {
  return Array.isArray(value) ? value.map(record) : [];
}
export function text(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.map(text).join(", ");
  if (typeof value === "object") {
    const item = record(value);
    return text(item.name ?? item.title ?? item.string ?? item.status ?? JSON.stringify(value));
  }
  return String(value);
}
export function field(row: Row, path: string): unknown {
  return path.split(".").reduce<unknown>((value, key) => record(value)[key], row);
}
export function slug(row: Row): string {
  return String(record(row.id).slug ?? row.slug ?? "");
}
export function message(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
export function jsonBody(value: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(value),
  };
}
export function date(value: unknown): string {
  if (!value) return "—";
  const raw = String(value);
  const normalized = /^\d{14}$/.test(raw)
    ? raw.replace(/^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})$/, "$1-$2-$3T$4:$5:$6")
    : raw;
  const parsed = new Date(normalized);
  return Number.isNaN(parsed.getTime()) ? raw : dateFormatter.format(parsed);
}
