import { formatClock } from "../../lib/display-time";
const relativeTime = new Intl.RelativeTimeFormat("en-US", { numeric: "auto" });
export interface EpisodeDateFormat {
  dateStyle?: string;
  timeStyle?: string;
  fuzzyDating?: boolean;
}
export function episodeAirDate(value: string | undefined, format: EpisodeDateFormat = {}) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  if (format.fuzzyDating) {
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
  if (format.dateStyle === "%x") return date.toLocaleString();
  return formatClock(
    date,
    format.dateStyle ?? "%Y-%m-%d",
    (format.timeStyle ?? "%H:%M").replace(":%S", ""),
  ).trim();
}
