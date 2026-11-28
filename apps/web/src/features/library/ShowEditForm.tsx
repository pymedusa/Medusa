import { queryKeys } from "../../lib/query-keys";
import { ServerPathInput } from "../../components/ServerPathInput";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { QualitySelector } from "./QualitySelector";
import { errorText, json, type LibraryShow } from "./library-data";

const schema = z.object({
  location: z.string().min(1, "Enter a show folder"),
  language: z.string().min(2),
  paused: z.boolean(),
  anime: z.boolean(),
  scene: z.boolean(),
  sports: z.boolean(),
  airByDate: z.boolean(),
  dvdOrder: z.boolean(),
  seasonFolders: z.boolean(),
  subtitlesEnabled: z.boolean(),
  requiredWords: z.string(),
  ignoredWords: z.string(),
  allowed: z.array(z.number()),
  preferred: z.array(z.number()),
  formatShowLists: z.array(z.string()).nullable(),
});
const flags = [
  "paused",
  "anime",
  "scene",
  "sports",
  "airByDate",
  "dvdOrder",
  "seasonFolders",
  "subtitlesEnabled",
] as const;
const labels: Record<(typeof flags)[number], string> = {
  paused: "Pause monitoring",
  anime: "Anime",
  scene: "Use scene numbering",
  sports: "Sports",
  airByDate: "Air by date",
  dvdOrder: "DVD order",
  seasonFolders: "Season folders",
  subtitlesEnabled: "Download subtitles",
};
export function ShowEditForm({ show }: { show: LibraryShow }) {
  const client = useQueryClient();
  const defaults = useQuery({
    queryKey: ["configuration"],
    queryFn: () =>
      api<{
        anime?: { autoAnimeToList?: boolean; showlistDefaultAnime?: string[] };
        main?: { showDefaults?: { showLists?: string[] } };
      }>("config"),
  });
  const save = useMutation({
    mutationFn: (value: z.infer<typeof schema>) =>
      api(
        `series/${show.id.slug}`,
        json("PATCH", {
          language: value.language,
          config: {
            ...Object.fromEntries(flags.map((flag) => [flag, value[flag]])),
            location: value.location,
            ...(value.formatShowLists === null ? {} : { showLists: value.formatShowLists }),
            qualities: { allowed: value.allowed, preferred: value.preferred },
            release: {
              requiredWords: value.requiredWords
                .split(",")
                .map((word) => word.trim())
                .filter(Boolean),
              ignoredWords: value.ignoredWords
                .split(",")
                .map((word) => word.trim())
                .filter(Boolean),
            },
          },
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.show({ slug: show.id.slug }) });
      await client.invalidateQueries({ queryKey: ["shows"] });
    },
  });
  const form = useForm({
    defaultValues: {
      location: show.config.location ?? "",
      language: show.language ?? "en",
      paused: !!show.config.paused,
      anime: !!show.config.anime,
      scene: !!show.config.scene,
      sports: !!show.config.sports,
      airByDate: !!show.config.airByDate,
      dvdOrder: !!show.config.dvdOrder,
      seasonFolders: !!show.config.seasonFolders,
      subtitlesEnabled: !!show.config.subtitlesEnabled,
      requiredWords: show.config.release?.requiredWords?.join(", ") ?? "",
      ignoredWords: show.config.release?.ignoredWords?.join(", ") ?? "",
      allowed: show.config.qualities?.allowed ?? [],
      preferred: show.config.qualities?.preferred ?? [],
      formatShowLists: null as string[] | null,
    },
    validators: { onChange: schema },
    onSubmit: async ({ value }) => {
      await save.mutateAsync(value);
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
      <h2>Show settings</h2>
      <div className="form-grid">
        <form.Field name="location">
          {(field) => (
            <div className="field">
              <label htmlFor="show-location">Show folder</label>
              <ServerPathInput
                id="show-location"
                label="Show folder"
                value={field.state.value}
                onChange={field.handleChange}
                onBlur={field.handleBlur}
                required
              />
              {field.state.meta.errors.map((error, index) => (
                <span className="error" key={index}>
                  {error?.message}
                </span>
              ))}
            </div>
          )}
        </form.Field>
        {(["language", "requiredWords", "ignoredWords"] as const).map((name) => (
          <form.Field name={name} key={name}>
            {(field) => (
              <label className="field">
                {
                  {
                    location: "Show folder",
                    language: "Language code",
                    requiredWords: "Required release words (comma separated)",
                    ignoredWords: "Ignored release words (comma separated)",
                  }[name]
                }
                <input
                  value={field.state.value}
                  onBlur={field.handleBlur}
                  onChange={(event) => field.handleChange(event.target.value)}
                  aria-invalid={field.state.meta.errors.length > 0}
                />
                {field.state.meta.errors.map((error, index) => (
                  <span className="error" key={index}>
                    {error?.message}
                  </span>
                ))}
              </label>
            )}
          </form.Field>
        ))}
      </div>
      <fieldset className="checkbox-grid">
        <legend>Monitoring and organization</legend>
        {flags.map((name) => (
          <form.Field name={name} key={name}>
            {(field) => (
              <label>
                <input
                  type="checkbox"
                  checked={field.state.value}
                  disabled={name === "anime" && defaults.isPending}
                  onChange={(event) => {
                    const checked = event.target.checked;
                    field.handleChange(checked);
                    if (["anime", "sports", "airByDate"].includes(name) && checked) {
                      for (const format of ["anime", "sports", "airByDate"] as const) {
                        if (format !== name) form.setFieldValue(format, false);
                      }
                    }
                    if (name === "anime" && defaults.data?.anime?.autoAnimeToList) {
                      const lists = checked
                        ? defaults.data.anime.showlistDefaultAnime
                        : defaults.data.main?.showDefaults?.showLists;
                      form.setFieldValue("formatShowLists", [...new Set(lists ?? [])]);
                    }
                  }}
                />
                {labels[name]}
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
            label="Upgrade to preferred qualities"
            values={field.state.value}
            onChange={field.handleChange}
          />
        )}
      </form.Field>
      {save.error && (
        <p className="error" role="alert">
          {errorText(save.error)}
        </p>
      )}
      {save.isSuccess && <output className="success">Show settings saved.</output>}
      <button className="button" type="submit" disabled={save.isPending}>
        {save.isPending ? "Saving…" : "Save settings"}
      </button>
    </form>
  );
}
