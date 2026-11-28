import { text } from "../activity/data";
import type { Row } from "../activity/data";
export type IndexerChoice = { indexer: string; identifier: string };
type Props = {
  show: Row;
  choice: IndexerChoice;
  onChange: (value: IndexerChoice) => void;
};
export function ChangeIndexerFields({ show, choice, onChange }: Props) {
  return (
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
  );
}
