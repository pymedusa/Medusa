import { ScheduleSearchActions } from "./ScheduleSearchActions";
import { ShowExternalLinks } from "../library/ShowExternalLinks";
import { ShowQuality } from "../library/ShowQuality";
import { DisplayDate } from "../../components/DisplayDate";
import { AppLink } from "../../components/AppLink";
import { webRoot } from "../../lib/api";
import { DataTable } from "./DataTable";
import { ScheduleCalendar } from "./ScheduleCalendar";
import { ScheduleEpisodeCard } from "./ScheduleEpisodeCard";
import { scheduleCategories, useSchedule } from "./useSchedule";
import { message, record, text } from "./data";
import type { Row } from "./data";
import "./activity.css";
const columns = [
  {
    key: "showName",
    label: "Show",
    render: (row: Row) => (
      <AppLink href={`/home/displayShow?showslug=${encodeURIComponent(String(row.showSlug))}`}>
        {text(row.showName)}
      </AppLink>
    ),
  },
  { key: "episodeSlug", label: "Episode" },
  { key: "epName", label: "Title" },
  {
    key: "localAirTime",
    label: "Airdate",
    render: (row: Row) => <DisplayDate value={row.localAirTime} />,
  },
  { key: "network", label: "Network" },
  { key: "runtime", label: "Runtime" },
  {
    key: "quality",
    label: "Quality",
    render: (row: Row) => <ShowQuality values={[Number(row.quality ?? 0)]} />,
  },
  {
    key: "indexers",
    label: "Indexers",
    sortable: false,
    render: (row: Row) => (
      <ShowExternalLinks
        show={{
          id: { slug: String(row.showSlug) },
          title: String(row.showName),
          externals: Object.fromEntries(
            Object.entries(record(row.externals)).map(([key, value]) => [
              key.replace(/_id$/, ""),
              value,
            ]),
          ),
        }}
      />
    ),
  },
  {
    key: "search",
    label: "Search",
    sortable: false,
    render: (row: Row) => <ScheduleSearchActions episode={row} />,
  },
];
export function SchedulePage() {
  const state = useSchedule();
  return (
    <section>
      <div className="page-heading">
        <h1>Schedule</h1>
      </div>
      <div className="toolbar">
        {scheduleCategories.map((category) => (
          <label key={category}>
            <input
              type="checkbox"
              checked={state.categories.includes(category)}
              onChange={(event) =>
                state.setCategories((current) =>
                  event.target.checked
                    ? [...current, category]
                    : current.filter((value) => value !== category),
                )
              }
            />
            {category}
          </label>
        ))}
        <a
          className="button secondary"
          href={`webcal://${window.location.host}${webRoot}/calendar`}
        >
          Subscribe
        </a>
        <label>
          <input
            type="checkbox"
            checked={state.paused}
            onChange={(event) => state.changePaused(event.target.checked)}
          />
          Show Paused
        </label>
        <label className="field">
          Layout
          <select value={state.layout} onChange={(event) => state.changeLayout(event.target.value)}>
            {["poster", "calendar", "banner", "list"].map((layout) => (
              <option key={layout} value={layout}>
                {layout.charAt(0).toUpperCase() + layout.slice(1)}
              </option>
            ))}
          </select>
        </label>
        {!["calendar", "list"].includes(state.layout) && (
          <label className="field">
            Sort By
            <select value={state.sort} onChange={(event) => state.changeSort(event.target.value)}>
              <option value="date">Date</option>
              <option value="network">Network</option>
              <option value="show">Show</option>
            </select>
          </label>
        )}
      </div>
      {state.query.isPending && state.categories.length > 0 && <output>Loading schedule…</output>}
      {(state.query.error || state.save.error) && (
        <p role="alert" className="error">
          {message(state.query.error ?? state.save.error)}
        </p>
      )}
      {state.layout === "list" ? (
        <DataTable
          data={state.data}
          fields={columns}
          caption="Coming episodes"
          pagination={false}
        />
      ) : state.layout === "calendar" ? (
        <ScheduleCalendar episodes={state.data} />
      ) : (
        <div className={state.layout === "banner" ? "schedule-banners" : "schedule-posters"}>
          {state.data.map((episode) => (
            <ScheduleEpisodeCard
              key={`${episode.showSlug}:${episode.episodeSlug}`}
              episode={episode}
              banner={state.layout === "banner"}
            />
          ))}
        </div>
      )}
      {!state.query.isPending && state.data.length === 0 && (
        <p className="muted">No episodes in the selected categories.</p>
      )}
    </section>
  );
}
