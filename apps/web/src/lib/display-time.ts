/** The API's scheduler nextRun value is milliseconds, as in the original UI. */
export function formatDuration(milliseconds: number | null | undefined) {
  if (milliseconds === null) return "Disabled";
  if (milliseconds === undefined) return "??:??:??";
  const total = Math.max(0, Math.round(milliseconds / 1000));
  const days = Math.floor(total / 86400);
  return `${days ? `${days} ${days === 1 ? "day" : "days"}, ` : ""}${Math.floor((total % 86400) / 3600)}:${String(Math.floor((total % 3600) / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}
export function formatClock(now: Date, dateStyle = "%x", timeStyle = "%I:%M:%S %p") {
  const pad = (value: number) => String(value).padStart(2, "0");
  const localized = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("en-US", options).format(now);
  const tokens: Record<string, string> = {
    "%x": localized({ year: "numeric", month: "2-digit", day: "2-digit" }),
    "%Y": String(now.getFullYear()),
    "%y": String(now.getFullYear()).slice(-2),
    "%m": pad(now.getMonth() + 1),
    "%d": pad(now.getDate()),
    "%a": localized({ weekday: "short" }),
    "%A": localized({ weekday: "long" }),
    "%b": localized({ month: "short" }),
    "%B": localized({ month: "long" }),
    "%H": pad(now.getHours()),
    "%I": pad(now.getHours() % 12 || 12),
    "%M": pad(now.getMinutes()),
    "%S": pad(now.getSeconds()),
    "%p": now.getHours() < 12 ? "AM" : "PM",
    "%%": "%",
  };
  return `${dateStyle} ${timeStyle}`.replace(/%[%a-zA-Z]/g, (token) => tokens[token] ?? token);
}
