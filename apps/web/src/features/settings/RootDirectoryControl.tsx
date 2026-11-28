import { useState } from "react";
export function RootDirectoryControl({
  value,
  onChange,
  id,
}: {
  value: string;
  onChange: (value: string) => void;
  id: string;
}) {
  const [path, setPath] = useState("");
  const lines = value.split("\n");
  const defaultIndex = Number(lines[0] ?? 0) || 0;
  const paths = lines.slice(1).filter(Boolean);
  const update = (next: string[], index = defaultIndex) =>
    onChange(next.length ? [Math.min(index, next.length - 1), ...next].join("\n") : "");
  return (
    <div id={id}>
      <ul className="root-directories">
        {paths.map((folder, index) => (
          <li key={folder}>
            <label>
              <input
                type="radio"
                name={`${id}-default`}
                checked={index === defaultIndex}
                onChange={() => update(paths, index)}
              />
              <span>{folder}</span>
            </label>
            <button
              type="button"
              className="button secondary"
              onClick={() =>
                update(
                  paths.filter((item) => item !== folder),
                  index < defaultIndex ? defaultIndex - 1 : defaultIndex,
                )
              }
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
      <label className="sr-only" htmlFor={`${id}-add`}>
        Folder path
      </label>
      <div className="toolbar">
        <input
          id={`${id}-add`}
          value={path}
          onChange={(event) => setPath(event.target.value)}
          placeholder="/path/to/shows"
        />
        <button
          className="button secondary"
          type="button"
          disabled={!path.trim() || paths.includes(path.trim())}
          onClick={() => {
            update([...paths, path.trim()]);
            setPath("");
          }}
        >
          Add
        </button>
      </div>
      <p className="setting-explanation">
        Select the default directory. Changes apply when you save.
      </p>
    </div>
  );
}
