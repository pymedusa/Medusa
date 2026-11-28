import { ServerPathInput } from "../../components/ServerPathInput";
import { ShowQualityChooser } from "./ShowQualityChooser";
import type { ShowEditFieldsProps } from "./show-edit-data";
const names = new Intl.DisplayNames(["en"], { type: "language" });
export function ShowEditMain({
  draft,
  onChange,
  settings,
  slug,
}: ShowEditFieldsProps & { slug: string }) {
  const languages = [
    ...new Set([draft.language, ...(settings?.indexers?.main?.validLanguages ?? ["en"])]),
  ];
  return (
    <div className="show-edit-group">
      <h3>Main Settings</h3>
      <fieldset>
        <div className="show-edit-row">
          <label htmlFor="show-location">Show Location</label>
          <div>
            <ServerPathInput
              id="show-location"
              label="Show Location"
              value={draft.location}
              onChange={(location) => onChange({ location })}
              required
            />
          </div>
        </div>
        <div className="show-edit-row">
          <label htmlFor="show-quality-preset">Quality</label>
          <ShowQualityChooser
            slug={slug}
            value={{ allowed: draft.allowed, preferred: draft.preferred }}
            onChange={onChange}
          />
        </div>
        <div className="show-edit-row">
          <label htmlFor="show-default-status">Default Episode Status</label>
          <div>
            <select
              id="show-default-status"
              value={draft.defaultEpisodeStatus}
              onChange={(event) => onChange({ defaultEpisodeStatus: event.target.value })}
            >
              {[...new Set(["Wanted", "Skipped", "Ignored", draft.defaultEpisodeStatus])].map(
                (status) => (
                  <option key={status}>{status}</option>
                ),
              )}
            </select>
            <p>This will set the status for future episodes.</p>
          </div>
        </div>
        <div className="show-edit-row">
          <label htmlFor="show-language">Info Language</label>
          <div>
            <select
              id="show-language"
              value={draft.language}
              onChange={(event) => onChange({ language: event.target.value })}
            >
              {languages.map((language) => (
                <option key={language} value={language}>
                  {names.of(language) ?? language}
                </option>
              ))}
            </select>
            <p>This only applies to episode filenames and the contents of metadata files.</p>
          </div>
        </div>
        {(["subtitlesEnabled", "paused"] as const).map((key) => (
          <div className="show-edit-row" key={key}>
            <label htmlFor={`show-${key}`}>{key === "paused" ? "Paused" : "Subtitles"}</label>
            <div>
              <input
                id={`show-${key}`}
                className="show-edit-toggle"
                type="checkbox"
                checked={draft[key]}
                onChange={(event) => onChange({ [key]: event.target.checked })}
              />
              <span>
                {key === "paused"
                  ? "pause this show (Medusa will not download episodes)"
                  : "search for subtitles"}
              </span>
            </div>
          </div>
        ))}
      </fieldset>
    </div>
  );
}
