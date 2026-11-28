import { useState } from "react";
import { errorText } from "./library-data";
import { useEpisodeOperations } from "./useEpisodeOperations";
export function EpisodeBulkActions({
  slug,
  selected,
  clear,
  qualities,
}: {
  slug: string;
  selected: string[];
  clear: () => void;
  qualities: Map<number, string>;
}) {
  const [status, setStatus] = useState("");
  const [quality, setQuality] = useState("");
  const update = useEpisodeOperations(slug);
  const disabled = !selected.length || update.isPending;
  return (
    <div className="episode-bulk-actions">
      <label>
        <span className="sr-only">Change status to:</span>
        <select value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">Change status to:</option>
          {[
            [3, "Wanted"],
            [5, "Skipped"],
            [7, "Ignored"],
            [6, "Archived"],
            [4, "Downloaded"],
            [11, "Failed"],
          ].map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span className="sr-only">Change quality to:</span>
        <select value={quality} onChange={(event) => setQuality(event.target.value)}>
          <option value="">Change quality to:</option>
          {[...qualities].map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        className="button"
        aria-label="Apply status"
        disabled={disabled || (!status && !quality)}
        onClick={() =>
          update.mutate(
            {
              action: "patch",
              episodes: selected,
              patch: {
                ...(status ? { status: Number(status) } : {}),
                ...(quality ? { quality: Number(quality) } : {}),
              },
            },
            { onSuccess: clear },
          )
        }
      >
        Go
      </button>
      <button
        type="button"
        className="button secondary"
        disabled={disabled}
        onClick={() =>
          update.mutate({ action: "search", episodes: selected }, { onSuccess: clear })
        }
      >
        Search selected
      </button>
      <button
        type="button"
        className="button secondary"
        disabled={disabled}
        onClick={() => {
          if (
            window.confirm(
              `Remove ${selected.length} selected episodes from the database? Files will stay on disk.`,
            )
          )
            update.mutate({ action: "delete", episodes: selected }, { onSuccess: clear });
        }}
      >
        Remove episode records
      </button>
      <span>{selected.length} episodes selected</span>
      {selected.length > 0 && (
        <button type="button" className="plain-button" onClick={clear}>
          clear
        </button>
      )}
      {update.error && (
        <p className="error" role="alert">
          {errorText(update.error)}
        </p>
      )}
      {update.isSuccess && <output className="success">Episode operation completed.</output>}
    </div>
  );
}
