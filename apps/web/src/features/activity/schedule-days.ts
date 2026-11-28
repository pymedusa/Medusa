import { absoluteDisplayDate, type DatePreferences } from "../../lib/display-time";
import type { Row } from "./data";
export type ScheduleDay = { date: string; episodes: Row[]; gap: boolean };
export function scheduleDays(episodes: Row[], preferences: DatePreferences): ScheduleDay[] {
  const grouped = new Map<string, Row[]>();
  for (const episode of episodes) {
    const day = absoluteDisplayDate(
      episode.localAirTime ?? episode.airdate,
      { ...preferences, dateStyle: "%Y-%m-%d", trimZero: false },
      { dateOnly: true },
    );
    if (!day) continue;
    const values = grouped.get(day) ?? [];
    values.push(episode);
    grouped.set(day, values);
  }
  const result: ScheduleDay[] = [];
  for (const [date, values] of [...grouped.entries()].sort(([a], [b]) => a.localeCompare(b))) {
    const previous = result.at(-1);
    if (previous) {
      const difference = (Date.parse(date) - Date.parse(previous.date)) / 86400000;
      if (difference > 1)
        result.push({
          date: new Date(Date.parse(previous.date) + 86400000).toISOString().slice(0, 10),
          episodes: [],
          gap: difference > 2,
        });
    }
    result.push({ date, episodes: values, gap: false });
  }
  return result;
}
