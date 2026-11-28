import { useState } from "react";
import { AppLink } from "../../components/AppLink";
import { text } from "./data";
import type { Row } from "./data";
import { absoluteDisplayDate } from "../../lib/display-time";
import { useDatePreferences } from "../../lib/use-date-preferences";
const monthFormat = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" });
const weekdayFormat = new Intl.DateTimeFormat(undefined, { weekday: "short" });
const weekdays = Array.from({ length: 7 }, (_, index) =>
  weekdayFormat.format(new Date(2024, 0, index + 1)),
);
export function ScheduleCalendar({ episodes }: { episodes: Row[] }) {
  const preferences = useDatePreferences();
  const [month, setMonth] = useState(
    () => new Date(new Date().getFullYear(), new Date().getMonth(), 1),
  );
  const offset = (month.getDay() + 6) % 7;
  const days = Array.from(
    {
      length:
        Math.ceil((new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate() + offset) / 7) *
        7,
    },
    (_, index) => new Date(month.getFullYear(), month.getMonth(), index - offset + 1),
  );
  return (
    <div>
      <div className="toolbar">
        <button
          type="button"
          className="button secondary"
          onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}
        >
          Previous month
        </button>
        <h2>{monthFormat.format(month)}</h2>
        <button
          type="button"
          className="button secondary"
          onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}
        >
          Next month
        </button>
      </div>
      <div className="schedule-calendar-scroll">
        <div className="schedule-calendar">
          {weekdays.map((day) => (
            <div key={day} className="schedule-weekday">
              {day}
            </div>
          ))}
          {days.map((day) => {
            const key = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
            return (
              <div
                key={key}
                className={
                  day.getMonth() === month.getMonth() ? "schedule-day" : "schedule-day muted"
                }
              >
                <time dateTime={key}>{day.getDate()}</time>
                {episodes
                  .filter(
                    (episode) =>
                      absoluteDisplayDate(
                        episode.localAirTime ?? episode.airdate,
                        { ...preferences, dateStyle: "%Y-%m-%d", trimZero: false },
                        { dateOnly: true },
                      ) === key,
                  )
                  .map((episode) => (
                    <p key={`${episode.showSlug}:${episode.episodeSlug}`}>
                      <AppLink
                        href={`/home/displayShow?showslug=${encodeURIComponent(String(episode.showSlug))}`}
                      >
                        {text(episode.showName)}
                      </AppLink>
                      <br />
                      {text(episode.episodeSlug)}
                    </p>
                  ))}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
