import { QualitySelector } from "./QualitySelector";
import { addShowDefaults } from "./add-show-defaults";
export type ExistingShowOptions = ReturnType<typeof addShowDefaults>;
export function ExistingImportOptions({
  value,
  onChange,
}: {
  value: ExistingShowOptions;
  onChange: (patch: Partial<ExistingShowOptions>) => void;
}) {
  return (
    <fieldset>
      <legend>Customize Options</legend>
      {(["status", "statusAfter"] as const).map((name) => (
        <label className="field" key={name}>
          {name === "status" ? "Existing episode status" : "Future episode status"}
          <select
            value={value[name]}
            onChange={(event) => onChange({ [name]: event.target.value })}
          >
            {["skipped", "wanted", "ignored", "archived"].map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </select>
        </label>
      ))}
      <label className="field">
        Metadata language
        <input
          value={value.language}
          onChange={(event) => onChange({ language: event.target.value })}
        />
      </label>
      {(["anime", "scene", "seasonFolders", "subtitles"] as const).map((name) => (
        <label key={name}>
          <input
            type="checkbox"
            checked={value[name]}
            onChange={(event) => onChange({ [name]: event.target.checked })}
          />
          {
            {
              anime: "Anime",
              scene: "Scene numbering",
              seasonFolders: "Season folders",
              subtitles: "Download subtitles",
            }[name]
          }
        </label>
      ))}
      <QualitySelector
        label="Allowed qualities"
        values={value.allowed}
        onChange={(allowed) => onChange({ allowed })}
      />
      <QualitySelector
        label="Preferred upgrade qualities"
        values={value.preferred}
        onChange={(preferred) => onChange({ preferred })}
      />
      <label className="field">
        Show lists (one per line)
        <textarea
          value={value.showLists}
          onChange={(event) => onChange({ showLists: event.target.value })}
        />
      </label>
    </fieldset>
  );
}
