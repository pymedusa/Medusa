import { useState } from "react";
import { ServerPathDialog } from "./ServerPathDialog";
import "./server-path.css";

export function ServerPathInput({
  id,
  label,
  value,
  onChange,
  onBlur,
  list,
  includeFiles = false,
  title = "Choose Directory",
  required = false,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (path: string) => void;
  onBlur?: () => void;
  list?: string;
  includeFiles?: boolean;
  title?: string;
  required?: boolean;
}) {
  const [browsing, setBrowsing] = useState(false);
  return (
    <div className="file-browser">
      <div className="file-browser-input">
        <input
          id={id}
          aria-label={label}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onBlur={onBlur}
          required={required}
          list={list}
        />
        <button
          className="button secondary"
          type="button"
          title={title}
          onClick={() => setBrowsing(true)}
        >
          Browse
        </button>
      </div>
      {browsing && (
        <ServerPathDialog
          initialPath={value}
          includeFiles={includeFiles}
          title={title}
          onClose={() => setBrowsing(false)}
          onSelect={(path) => {
            onChange(path);
            setBrowsing(false);
          }}
        />
      )}
    </div>
  );
}
