import { DisplayDate } from "../../components/DisplayDate";
import { text } from "./data";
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
            <DisplayDate value={event.actionDate} seconds /> — {text(event.statusName)} —{" "}
            {text(event.resource)} ({text(event.provider)})
          </li>
        ))}
      </ul>
    </details>
  );
}
