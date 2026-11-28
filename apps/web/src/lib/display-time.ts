/** The API's scheduler nextRun value is milliseconds, as in the original UI. */
export function formatDuration(milliseconds: number | null | undefined) {
  if (milliseconds === null) return "Disabled";
  if (milliseconds === undefined) return "??:??:??";
  const total = Math.max(0, Math.round(milliseconds / 1000));
  const days = Math.floor(total / 86400);
  return `${days ? `${days} ${days === 1 ? "day" : "days"}, ` : ""}${Math.floor((total % 86400) / 3600)}:${String(Math.floor((total % 3600) / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}
export interface DatePreferences {
  dateStyle?: string;
  timeStyle?: string;
  fuzzyDating?: boolean;
  trimZero?: boolean;
  timezoneDisplay?: string;
}
export interface DateDisplayOptions {
  seconds?: boolean;
  absolute?: boolean;
  dateOnly?: boolean;
}
const relativeTime = new Intl.RelativeTimeFormat("en-US", { numeric: "auto" });
const names = {
  shortWeekday: new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone: "UTC" }),
  longWeekday: new Intl.DateTimeFormat("en-US", { weekday: "long", timeZone: "UTC" }),
  shortMonth: new Intl.DateTimeFormat("en-US", { month: "short", timeZone: "UTC" }),
  longMonth: new Intl.DateTimeFormat("en-US", { month: "long", timeZone: "UTC" }),
};
const localeDates = {
  localDate: new Intl.DateTimeFormat(undefined),
  networkDate: new Intl.DateTimeFormat(undefined, { timeZone: "UTC" }),
  localTime: new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  }),
  networkTime: new Intl.DateTimeFormat(undefined, {
    timeZone: "UTC",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  }),
};
const localeClocks = {
  local: new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  }),
  localShort: new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }),
  network: new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
    timeZone: "UTC",
  }),
  networkShort: new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "UTC",
  }),
};
function localeTime(date: Date, network: boolean, seconds: boolean, trimZero = false) {
  const formatter = localeClocks[`${network ? "network" : "local"}${seconds ? "" : "Short"}`];
  if (!trimZero) return formatter.format(date);
  return formatter
    .formatToParts(date)
    .map((part) => (trimZero && part.type === "hour" ? part.value.replace(/^0/, "") : part.value))
    .join("");
}
export function parseDisplayDate(value: unknown): Date | null {
  if (value === null || value === undefined || value === "") return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  if (typeof value === "number") {
    const date = new Date(Math.abs(value) < 100_000_000_000 ? value * 1000 : value);
    return Number.isNaN(date.getTime()) ? null : date;
  }
  if (typeof value !== "string") return null;
  const raw = value.replace(/^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})$/, "$1-$2-$3T$4:$5:$6");
  // A date without a time is a calendar day, not midnight UTC.
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(raw) ? `${raw}T00:00:00` : raw);
  return Number.isNaN(date.getTime()) ? null : date;
}
function clockParts(
  now: Date,
  dateStyle: string,
  timeStyle: string,
  trimZero = false,
  utc = false,
) {
  const pad = (value: number) => String(value).padStart(2, "0");
  const year = utc ? now.getUTCFullYear() : now.getFullYear();
  const month = utc ? now.getUTCMonth() : now.getMonth();
  const day = utc ? now.getUTCDate() : now.getDate();
  const hour = utc ? now.getUTCHours() : now.getHours();
  const minute = utc ? now.getUTCMinutes() : now.getMinutes();
  const second = utc ? now.getUTCSeconds() : now.getSeconds();
  const calendar = new Date(Date.UTC(year, month, day));
  const padded = trimZero ? String : pad;
  const tokens: Record<string, string> = {
    "%x": `${pad(month + 1)}/${padded(day)}/${year}`,
    "%Y": String(year),
    "%y": String(year).slice(-2),
    "%m": pad(month + 1),
    "%d": padded(day),
    "%a": names.shortWeekday.format(calendar),
    "%A": names.longWeekday.format(calendar),
    "%b": names.shortMonth.format(calendar),
    "%B": names.longMonth.format(calendar),
    "%H": padded(hour),
    "%I": padded(hour % 12 || 12),
    "%M": pad(minute),
    "%S": pad(second),
    "%p": hour < 12 ? "AM" : "PM",
    "%%": "%",
  };
  return `${dateStyle} ${timeStyle}`
    .replace(/%[%a-zA-Z]/g, (token) => tokens[token] ?? token)
    .trim();
}
export function formatClock(
  now: Date,
  dateStyle = "%x",
  timeStyle = "%I:%M:%S %p",
  trimZero = false,
) {
  return timeStyle === "%x"
    ? `${clockParts(now, dateStyle, "", trimZero)} ${localeTime(now, false, true, trimZero)}`
    : clockParts(now, dateStyle, timeStyle, trimZero);
}
export function absoluteDisplayDate(
  value: unknown,
  preferences: DatePreferences = {},
  options: DateDisplayOptions = {},
) {
  let date = parseDisplayDate(value);
  if (!date) return "";
  const network =
    preferences.timezoneDisplay === "network" &&
    typeof value === "string" &&
    /(?:Z|[+-]\d{2}:?\d{2})$/.test(value);
  // Keep the network's wall-clock fields supplied by the API instead of converting them to browser local time.
  if (network) date = new Date(String(value).replace(/(?:Z|[+-]\d{2}:?\d{2})$/, "Z"));
  const dateOnly =
    options.dateOnly || (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value));
  if (preferences.dateStyle === "%x") {
    const formatter = localeDates[`${network ? "network" : "local"}${dateOnly ? "Date" : "Time"}`];
    if (!preferences.trimZero) return formatter.format(date);
    return formatter
      .formatToParts(date)
      .map((part) =>
        preferences.trimZero && (part.type === "day" || part.type === "hour")
          ? part.value.replace(/^0/, "")
          : part.value,
      )
      .join("");
  }
  if (!dateOnly && preferences.timeStyle === "%x")
    return `${clockParts(date, preferences.dateStyle ?? "%Y-%m-%d", "", preferences.trimZero, network)} ${localeTime(date, network, options.seconds ?? false, preferences.trimZero)}`;
  const time = dateOnly ? "" : (preferences.timeStyle ?? "%H:%M");
  return clockParts(
    date,
    preferences.dateStyle ?? "%Y-%m-%d",
    options.seconds ? time : time.replace(":%S", ""),
    preferences.trimZero,
    network,
  );
}
export function displayDate(
  value: unknown,
  preferences: DatePreferences = {},
  options: DateDisplayOptions = {},
) {
  const date = parseDisplayDate(value);
  if (!date) return "";
  if (!preferences.fuzzyDating || options.absolute)
    return absoluteDisplayDate(value, preferences, options);
  const seconds = (date.getTime() - Date.now()) / 1000;
  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ["year", 31536000],
    ["month", 2592000],
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
    ["second", 1],
  ];
  const [unit, duration] =
    units.find(([, size]) => Math.abs(seconds) >= size) ?? units[units.length - 1]!;
  return relativeTime.format(Math.round(seconds / duration), unit);
}
