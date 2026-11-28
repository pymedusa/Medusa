import { AppLink } from "../../components/AppLink";
import { ShowPoster } from "../library/ShowPoster";
import { absoluteDisplayDate } from "../../lib/display-time";
import { useDatePreferences } from "../../lib/use-date-preferences";
import { text } from "./data";
import type { ScheduleDay } from "./schedule-days";
const weekday = new Intl.DateTimeFormat(undefined, { weekday: "long", timeZone: "UTC" });
export function ScheduleCalendarDay({ day }: { day: ScheduleDay }) {
  const preferences = useDatePreferences();
  const header = weekday.format(new Date(`${day.date}T12:00:00Z`));
  return (
    <section className="schedule-day">
      <time
        className="schedule-day-header"
        dateTime={day.date}
        title={day.episodes.length ? `airs ${day.date}` : "No shows for this day"}
      >
        {header}
        {day.gap ? " …" : ""}
      </time>
      <ul>
        {day.episodes.length ? (
          day.episodes.map((episode) => (
            <li
              key={`${episode.showSlug}:${episode.episodeSlug}`}
              className="schedule-calendar-show"
            >
              <AppLink
                aria-label={String(episode.showName)}
                href={`/home/displayShow?showslug=${encodeURIComponent(String(episode.showSlug))}`}
              >
                <ShowPoster slug={String(episode.showSlug)} title={String(episode.showName)} />
              </AppLink>
              <div className="schedule-calendar-text">
                <span>
                  {absoluteDisplayDate(episode.localAirTime, { ...preferences, dateStyle: "" })} on{" "}
                  {text(episode.network)}
                </span>
                <span title={String(episode.epName)}>
                  {text(episode.episodeSlug)} - {text(episode.epName)}
                </span>
              </div>
            </li>
          ))
        ) : (
          <li className="schedule-calendar-text">No shows for this day</li>
        )}
      </ul>
    </section>
  );
}
