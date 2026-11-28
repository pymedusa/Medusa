import { date, text } from "./data";
import type { Row } from "./data";
export function HistoryEvents({ events }: { events: Row[] }) {
  return (
    <details>
      <summary>
        {events.length} events · {text(events[0]?.statusName)}
      </summary>
      <ul>
        {events.map((event) => (
          <li key={String(event.id)}>
            {date(event.actionDate)} — {text(event.statusName)} — {text(event.resource)} (
            {text(event.provider)})
          </li>
        ))}
      </ul>
    </details>
  );
}
