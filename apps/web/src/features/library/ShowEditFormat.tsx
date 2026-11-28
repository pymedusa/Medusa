import type { ShowEditDraft, ShowEditFieldsProps } from "./show-edit-data";
const flags = [
  [
    "airByDate",
    "Air by date",
    "check if the show is released as Show.03.02.2010 rather than Show.S02E03",
  ],
  ["anime", "Anime", "enable if the shows episodes are released using absolute numbering"],
  [
    "sports",
    "Sports",
    "enable if the show is a sporting or MMA event released as Show.03.02.2010 rather than Show.S02E03",
  ],
  ["templates", "Search templates", "enable advanced search templates"],
  [
    "seasonFolders",
    "Season",
    "group episodes by season folder (disable to store in a single folder)",
  ],
  [
    "scene",
    "Scene Numbering",
    "search by scene numbering (disable to search by indexer numbering)",
  ],
  ["dvdOrder", "DVD Order", "use the DVD order instead of the air order"],
] as const;
export function ShowEditFormat({ draft, onChange, settings }: ShowEditFieldsProps) {
  const change = (key: (typeof flags)[number][0], checked: boolean) => {
    const patch: Partial<ShowEditDraft> = { [key]: checked };
    if (checked && ["anime", "sports", "airByDate"].includes(key))
      for (const other of ["anime", "sports", "airByDate"] as const)
        if (other !== key) patch[other] = false;
    if (key === "anime" && settings?.anime?.autoAnimeToList)
      patch.showLists = [
        ...new Set(
          checked
            ? (settings.anime.showlistDefaultAnime ?? [])
            : (settings.main?.showDefaults?.showLists ?? []),
        ),
      ];
    onChange(patch);
  };
  const lists = [
    ...new Set([
      ...(settings?.layout?.show?.showListOrder ?? []).map((value) => value.toLowerCase()),
      ...draft.showLists,
    ]),
  ];
  return (
    <div className="show-edit-group">
      <h3>Format Settings</h3>
      <fieldset>
        {flags.map(([key, label, help]) => (
          <div className="show-edit-row" key={key}>
            <label htmlFor={`show-${key}`}>{label}</label>
            <div>
              <input
                id={`show-${key}`}
                type="checkbox"
                className="show-edit-toggle"
                checked={draft[key]}
                onChange={(event) => change(key, event.target.checked)}
              />
              <span>{help}</span>
              {key === "anime" && <p>For example as Show.265 rather than Show.S02E03</p>}
              {(key === "airByDate" || key === "sports") && (
                <p className="error">
                  In case of an air date conflict between regular and special episodes, the latter
                  will be ignored.
                </p>
              )}
              {key === "dvdOrder" && (
                <p>
                  A "Force Full Update" is necessary, and if you have existing episodes you need to
                  sort them manually.
                </p>
              )}
            </div>
          </div>
        ))}
        {draft.anime &&
          (["whitelist", "blacklist"] as const).map((key) => (
            <div className="show-edit-row" key={key}>
              <label htmlFor={`show-${key}`}>
                {key === "whitelist"
                  ? "Allowed anime release groups"
                  : "Blocked anime release groups"}
              </label>
              <div>
                <input
                  id={`show-${key}`}
                  value={draft[key]}
                  onChange={(event) => onChange({ [key]: event.target.value })}
                />
                <p>Separate release group names with commas.</p>
              </div>
            </div>
          ))}
        <div className="show-edit-row">
          <label htmlFor="show-lists">Display in show lists</label>
          <div>
            <select
              id="show-lists"
              multiple
              value={draft.showLists}
              onChange={(event) =>
                onChange({
                  showLists: Array.from(event.target.selectedOptions, (option) => option.value),
                })
              }
            >
              {lists.map((list) => (
                <option key={list}>{list}</option>
              ))}
            </select>
          </div>
        </div>
      </fieldset>
    </div>
  );
}
