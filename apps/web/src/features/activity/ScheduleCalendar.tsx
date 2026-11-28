import type { Row } from "./data";
import { useDatePreferences } from "../../lib/use-date-preferences";
import { scheduleDays } from "./schedule-days";
import { ScheduleCalendarDay } from "./ScheduleCalendarDay";
export function ScheduleCalendar({ episodes }: { episodes: Row[] }) {
  const preferences = useDatePreferences();
  return (
    <div className="schedule-calendar">
      <div className="schedule-day-columns">
        {scheduleDays(episodes, preferences).map((day) => (
          <ScheduleCalendarDay key={day.date} day={day} />
        ))}
      </div>
    </div>
  );
}
