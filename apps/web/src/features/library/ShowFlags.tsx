import { queryKeys } from "../../lib/query-keys";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, webRoot } from "../../lib/api";
import { errorText, json, type LibraryShow } from "./library-data";
const fields = {
  subtitlesEnabled: "Subtitles",
  seasonFolders: "Season Folders",
  paused: "Paused",
  airByDate: "Air-by-Date",
  sports: "Sports",
  anime: "Anime",
  dvdOrder: "DVD Order",
  scene: "Scene Numbering",
};
export function ShowFlags({ show }: { show: LibraryShow }) {
  const client = useQueryClient();
  const update = useMutation({
    mutationFn: (key: string) =>
      api(`series/${show.id.slug}`, json("PATCH", { config: { [key]: !show.config[key] } })),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.show({ slug: show.id.slug }) }),
        client.invalidateQueries({ queryKey: ["shows"] }),
      ]),
  });
  return (
    <div className="show-status-flags">
      <table className="show-flags-table">
        <tbody>
          {show.language && (
            <tr>
              <th scope="row">Info Language:</th>
              <td>{show.language}</td>
            </tr>
          )}
          {Object.entries(fields).map(([key, label]) => (
            <tr key={key}>
              <th scope="row">{label}:</th>
              <td>
                {key === "seasonFolders" ? (
                  <img
                    src={`${webRoot}/images/${show.config[key] ? "yes" : "no"}16.png`}
                    alt={show.config[key] ? "yes" : "no"}
                    width={16}
                    height={16}
                  />
                ) : (
                  <button
                    type="button"
                    className="plain-button"
                    aria-label={`${label}: ${show.config[key] ? "enabled" : "disabled"}`}
                    aria-pressed={!!show.config[key]}
                    disabled={update.isPending}
                    onClick={() => update.mutate(key)}
                  >
                    <img
                      src={`${webRoot}/images/${show.config[key] ? "yes" : "no"}16.png`}
                      alt=""
                      width={16}
                      height={16}
                    />
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {update.error && <p role="alert">{errorText(update.error)}</p>}
    </div>
  );
}
