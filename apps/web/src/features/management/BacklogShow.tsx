import { AppLink } from "../../components/AppLink";
import { DisplayDate } from "../../components/DisplayDate";
import { DataTable } from "../activity/DataTable";
import { record, rows, text, type Row } from "../activity/data";
import { BacklogEpisodeActions } from "./BacklogEpisodeActions";
import type { BacklogAction } from "./BacklogEpisodeActions";
export function BacklogShow({
  show,
  pending,
  onAction,
}: {
  show: Row;
  pending: boolean;
  onAction: (action: BacklogAction) => void;
}) {
  const slug = String(show.slug);
  const fields = [
    { key: "slug", label: "Episode" },
    {
      key: "statusString",
      label: "Status / Quality",
      render: (episode: Row) => `${text(episode.statusString)} ${text(episode.qualityString)}`,
    },
    { key: "name", label: "Episode Title" },
    {
      key: "airdate",
      label: "Airdate",
      render: (episode: Row) => <DisplayDate value={episode.airdate} />,
    },
    {
      key: "actions",
      label: "Actions",
      sortable: false,
      render: (episode: Row) => (
        <BacklogEpisodeActions
          show={slug}
          episode={episode}
          pending={pending}
          onAction={onAction}
        />
      ),
    },
  ];
  return (
    <section id={`show-${slug}`} className="backlog-show">
      <div className="toolbar">
        <h2>
          <AppLink href={`/home/displayShow?showslug=${encodeURIComponent(slug)}`}>
            {text(show.name)}
          </AppLink>
        </h2>
        <span>Wanted: {text(record(show.episodeCount).wanted ?? 0)}</span>
        <span>Quality: {text(record(show.episodeCount).quality ?? 0)}</span>
        <button
          className="button secondary"
          type="button"
          disabled={pending}
          onClick={() => onAction({ show: slug })}
        >
          Force Backlog
        </button>
        <AppLink
          className="button secondary"
          href={`/home/editShow?showslug=${encodeURIComponent(slug)}`}
        >
          Edit Show
        </AppLink>
      </div>
      <DataTable
        data={rows(show.episodes)}
        fields={fields}
        caption={`${text(show.name)} backlog`}
        pagination={false}
        filter={false}
      />
    </section>
  );
}
