import { ServerPathInput } from "../../components/ServerPathInput";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { QualitySelector } from "./QualitySelector";
import { errorText, indexerNames, json, type IndexerResult } from "./library-data";

export function AddShowForm({
  show,
  directory = "",
  onAdded,
}: {
  show: IndexerResult;
  directory?: string;
  onAdded: () => void;
}) {
  const client = useQueryClient();
  const roots = useQuery({
    queryKey: ["root-dirs"],
    queryFn: () => api<{ rootDirs: (string | number)[] }>("config/main"),
  });
  const add = useMutation({
    mutationFn: (options: object) =>
      api(
        "series",
        json("POST", { id: { [indexerNames[show.indexerId] ?? show.indexer]: show.id }, options }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["shows"] });
      onAdded();
    },
  });
  const form = useForm({
    defaultValues: {
      folder: directory,
      language: "en",
      status: "skipped",
      anime: false,
      scene: false,
      seasonFolders: true,
      subtitles: false,
      allowed: [] as number[],
      preferred: [] as number[],
    },
    validators: {
      onChange: z.object({
        folder: z.string().min(1, "Select a library folder"),
        language: z.string().min(2),
        status: z.string(),
        anime: z.boolean(),
        scene: z.boolean(),
        seasonFolders: z.boolean(),
        subtitles: z.boolean(),
        allowed: z.array(z.number()),
        preferred: z.array(z.number()),
      }),
    },
    onSubmit: async ({ value }) => {
      await add.mutateAsync({
        [directory ? "showDir" : "rootDir"]: value.folder,
        language: value.language,
        status: { skipped: 5, wanted: 3, ignored: 7, archived: 6 }[
          value.status as "skipped" | "wanted" | "ignored" | "archived"
        ],
        anime: value.anime,
        scene: value.scene,
        seasonFolders: value.seasonFolders,
        subtitles: value.subtitles,
        quality: { allowed: value.allowed, preferred: value.preferred },
      });
    },
  });
  return (
    <form
      className="panel"
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      <h2>Add {show.title}</h2>
      <p className="muted">
        {show.network} · {show.date}
      </p>
      <div className="form-grid">
        <form.Field name="folder">
          {(field) => (
            <div className="field">
              <label htmlFor="add-show-folder">
                {directory ? "Existing show folder" : "Library root folder"}
              </label>
              <ServerPathInput
                id="add-show-folder"
                label={directory ? "Existing show folder" : "Library root folder"}
                list="library-root-folders"
                value={field.state.value}
                onChange={field.handleChange}
                required
              />
              <datalist id="library-root-folders">
                {roots.data?.rootDirs.slice(1).map((root) => (
                  <option key={String(root)} value={String(root)}>
                    {String(root)}
                  </option>
                ))}
              </datalist>
              {field.state.meta.errors.map((error, index) => (
                <span key={index} className="error">
                  {error?.message}
                </span>
              ))}
            </div>
          )}
        </form.Field>
        <form.Field name="language">
          {(field) => (
            <label className="field">
              Metadata language
              <input
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                required
              />
            </label>
          )}
        </form.Field>
        <form.Field name="status">
          {(field) => (
            <label className="field">
              Existing episode status
              <select
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
              >
                <option value="skipped">Skipped</option>
                <option value="wanted">Wanted</option>
                <option value="ignored">Ignored</option>
                <option value="archived">Archived</option>
              </select>
            </label>
          )}
        </form.Field>
      </div>
      <fieldset className="checkbox-grid">
        <legend>Show options</legend>
        {(["anime", "scene", "seasonFolders", "subtitles"] as const).map((name) => (
          <form.Field name={name} key={name}>
            {(field) => (
              <label>
                <input
                  type="checkbox"
                  checked={field.state.value}
                  onChange={(event) => field.handleChange(event.target.checked)}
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
            )}
          </form.Field>
        ))}
      </fieldset>
      <form.Field name="allowed">
        {(field) => (
          <QualitySelector
            label="Allowed qualities"
            values={field.state.value}
            onChange={field.handleChange}
          />
        )}
      </form.Field>
      <form.Field name="preferred">
        {(field) => (
          <QualitySelector
            label="Preferred upgrade qualities"
            values={field.state.value}
            onChange={field.handleChange}
          />
        )}
      </form.Field>
      {add.error && (
        <p role="alert" className="error">
          {errorText(add.error)}
        </p>
      )}
      <button type="submit" className="button" disabled={add.isPending}>
        {add.isPending ? "Adding show…" : "Add to library"}
      </button>
    </form>
  );
}
