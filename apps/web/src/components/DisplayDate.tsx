import {
  absoluteDisplayDate,
  displayDate,
  parseDisplayDate,
  type DateDisplayOptions,
} from "../lib/display-time";
import { useDatePreferences } from "../lib/use-date-preferences";
export function DisplayDate({
  value,
  empty = "—",
  seconds,
  absolute,
  dateOnly,
}: DateDisplayOptions & { value: unknown; empty?: string }) {
  const preferences = useDatePreferences();
  const date = parseDisplayDate(value);
  if (!date) return <>{empty}</>;
  const options = { seconds, absolute, dateOnly };
  return (
    <time
      dateTime={date.toISOString()}
      title={absoluteDisplayDate(value, preferences, { ...options, seconds: true })}
    >
      {displayDate(value, preferences, options)}
    </time>
  );
}
