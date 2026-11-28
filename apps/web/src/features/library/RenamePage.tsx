import { queryKeys } from "../../lib/query-keys";
import { AppLink } from "../../components/AppLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { errorText, json, showPath, type Episode } from "./library-data";

export function RenamePage({ slug }: { slug: string }) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<string[]>([]);
  const preview = useQuery({
    queryKey: queryKeys.renamePreview({ slug }),
    enabled: false,
    queryFn: () =>
      api<Episode[]>(`series/${slug}/operation`, json("POST", { type: "TEST_RENAME" })),
  });
  const rename = useMutation({
    mutationFn: () =>
      api(
        `series/${slug}/operation`,
        json("POST", { type: "RENAME_EPISODES", episodes: selected }),
      ),
    onSuccess: () => {
      setSelected([]);
      void client.invalidateQueries({ queryKey: queryKeys.episodes({ slug }) });
      void preview.refetch();
    },
  });
  return (
    <section>
      <AppLink href={showPath(slug)}>← Back to show</AppLink>
      <h1>Preview episode renaming</h1>
      <div className="panel">
        <p>Review the current file and proposed path before applying your naming settings.</p>
        <div className="toolbar">
          <button
            type="button"
            className="button secondary"
            disabled={preview.isFetching || rename.isPending}
            onClick={() => {
              setSelected([]);
              void preview.refetch();
            }}
          >
            {preview.isFetching ? "Building preview…" : "Generate preview"}
          </button>
          <button
            type="button"
            className="button"
            disabled={!selected.length || rename.isPending}
            onClick={() => rename.mutate()}
          >
            {rename.isPending ? "Renaming…" : `Rename ${selected.length} selected episodes`}
          </button>
        </div>
        {(preview.error || rename.error) && (
          <p role="alert" className="error">
            {errorText(preview.error || rename.error)}
          </p>
        )}
        {rename.isSuccess && <output className="success">Selected episodes renamed.</output>}
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>
                  <input
                    type="checkbox"
                    aria-label="Select all rename candidates"
                    checked={!!preview.data?.length && selected.length === preview.data.length}
                    onChange={(event) =>
                      setSelected(
                        event.target.checked
                          ? (preview.data?.map((episode) => episode.slug) ?? [])
                          : [],
                      )
                    }
                  />
                </th>
                <th>Episode</th>
                <th>Current file</th>
                <th>Proposed path</th>
              </tr>
            </thead>
            <tbody>
              {preview.data?.map((episode) => (
                <tr key={episode.slug}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Rename ${episode.slug}`}
                      checked={selected.includes(episode.slug)}
                      onChange={(event) =>
                        setSelected((values) =>
                          event.target.checked
                            ? [...values, episode.slug]
                            : values.filter((value) => value !== episode.slug),
                        )
                      }
                    />
                  </td>
                  <td>
                    {episode.slug} · {episode.title}
                  </td>
                  <td>{episode.file?.location}</td>
                  <td>{episode.file?.properPath}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {preview.isSuccess && !preview.data.length && <p>No downloaded episode files to rename.</p>}
      </div>
    </section>
  );
}
