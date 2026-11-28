import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { webRequest } from "../../lib/api";
import { object } from "./configuration";
import { ShowNotificationForm } from "./ShowNotificationForm";

export function ShowNotifications() {
  const [selected, setSelected] = useState("");
  const query = useQuery({
    queryKey: ["show-notifications"],
    queryFn: async () => {
      const response = await webRequest<unknown>("home/loadShowNotifyLists");
      return object(typeof response === "string" ? JSON.parse(response) : response);
    },
  });
  const shows = Object.entries(query.data ?? {})
    .filter(([key]) => key !== "_size")
    .map(([slug, value]) => ({ ...object(value), slug }));
  const current = shows.find((show) => show.slug === selected);
  return (
    <section className="panel">
      <h2>Notifications for individual shows</h2>
      <label className="field">
        Show
        <select value={selected} onChange={(event) => setSelected(event.target.value)}>
          <option value="">Choose a show</option>
          {shows.map((show) => (
            <option key={show.slug} value={show.slug}>
              {String(object(show).name)}
            </option>
          ))}
        </select>
      </label>
      {query.isPending && <output>Loading shows…</output>}
      {query.isError && (
        <p className="error" role="alert">
          {query.error.message}
        </p>
      )}
      {current && <ShowNotificationForm key={current.slug} show={current} />}
    </section>
  );
}
