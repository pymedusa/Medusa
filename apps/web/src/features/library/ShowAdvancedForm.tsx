import { words, type ShowEditFieldsProps } from "./show-edit-data";
export function ShowAdvancedForm({ draft, onChange, settings }: ShowEditFieldsProps) {
  return (
    <div className="show-edit-group">
      <h3>Advanced Settings</h3>
      <fieldset>
        {(["ignored", "required"] as const).map((kind) => {
          const key = `${kind}Words` as const;
          const exclude = `${kind}WordsExclude` as const;
          const global = settings?.search?.filters?.[kind] ?? [];
          const local = words(draft[key]);
          const effective = draft[exclude]
            ? global.filter(
                (word) => !local.some((value) => value.toLowerCase() === word.toLowerCase()),
              )
            : [...new Set([...global, ...local])];
          return (
            <div key={kind}>
              <div className="show-edit-row">
                <label htmlFor={`show-${key}`}>
                  {kind === "ignored" ? "Ignored words" : "Required words"}
                </label>
                <div>
                  <input
                    id={`show-${key}`}
                    value={draft[key]}
                    onChange={(event) => onChange({ [key]: event.target.value })}
                  />
                  <p>
                    {kind === "ignored"
                      ? "Search results with one or more words from this list will be ignored."
                      : "Search results with no words from this list will be ignored."}{" "}
                    Separate entries with commas.
                  </p>
                </div>
              </div>
              <div className="show-edit-row">
                <label htmlFor={`show-${exclude}`}>
                  {kind === "ignored" ? "Exclude ignored words" : "Exclude required words"}
                </label>
                <div>
                  <input
                    type="checkbox"
                    className="show-edit-toggle"
                    id={`show-${exclude}`}
                    checked={draft[exclude]}
                    onChange={(event) => onChange({ [exclude]: event.target.checked })}
                  />
                  <span>Use this list to exclude these words from the global {kind} list</span>
                  <p>Currently the effective list is: {effective.join(", ")}</p>
                </div>
              </div>
            </div>
          );
        })}
        <div className="show-edit-row">
          <label htmlFor="show-airdate-offset">Airdate offset</label>
          <div>
            <input
              id="show-airdate-offset"
              type="number"
              min={-672}
              max={672}
              step={1}
              value={draft.airdateOffset}
              onChange={(event) => onChange({ airdateOffset: event.target.value })}
            />
            <p>
              Amount of hours we want to start searching early (-1) or late (1) for new episodes.
            </p>
            <p>This only applies to daily searches.</p>
          </div>
        </div>
      </fieldset>
    </div>
  );
}
