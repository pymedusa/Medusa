import { AppLink } from "../../components/AppLink";
import { slug, text } from "../activity/data";
import type { Row } from "../activity/data";
export type IndexerChoice = { selected: boolean; indexer: string; identifier: string };
type Props = {
  show: Row;
  choice: IndexerChoice;
  onChange: (value: IndexerChoice) => void;
  status?: string;
};
export function ChangeIndexerRow({ show, choice, onChange, status }: Props) {
  const id = slug(show);
  return (
    <tr>
      <td>
        <input
          type="checkbox"
          aria-label={`Select ${text(show.title)}`}
          checked={choice.selected}
          onChange={(event) => onChange({ ...choice, selected: event.target.checked })}
        />
      </td>
      <td>
        <AppLink href={`/home/displayShow?showslug=${encodeURIComponent(id)}`}>
          {text(show.title)}
        </AppLink>
      </td>
      <td>{id}</td>
      <td aria-label={`New indexer settings for ${text(show.title)}`}>
        <div className="toolbar">
          <label className="field">
            <span className="sr-only">New indexer for {text(show.title)}</span>
            <select
              value={choice.indexer}
              onChange={(event) => onChange({ ...choice, indexer: event.target.value })}
            >
              {["tvdb", "tvmaze", "tmdb"].map((indexer) => (
                <option key={indexer}>{indexer}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="sr-only">New show ID for {text(show.title)}</span>
            <input
              inputMode="numeric"
              pattern="[0-9]+"
              value={choice.identifier}
              onChange={(event) => onChange({ ...choice, identifier: event.target.value })}
              placeholder="Show ID"
            />
          </label>
        </div>
      </td>
      <td>{status ?? "Not started"}</td>
    </tr>
  );
}
