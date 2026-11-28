import { queryKeys } from "../../lib/query-keys";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { webRequest } from "../../lib/api";
import { errorText, type Episode } from "./library-data";

export function SceneNumberingForm({
  slug,
  episode,
  anime,
}: {
  slug: string;
  episode: Episode;
  anime?: boolean;
}) {
  const client = useQueryClient();
  const update = useMutation({
    mutationFn: async (value: string) => {
      const parts = value.split("x");
      const fields = anime
        ? { for_absolute: String(episode.absoluteNumber ?? ""), scene_absolute: value }
        : {
            for_season: String(episode.season),
            for_episode: String(episode.episode),
            scene_season: parts[0] ?? "",
            scene_episode: parts[1] ?? "",
          };
      const parameters = new URLSearchParams({ showslug: slug });
      Object.entries(fields).forEach(([key, entry]) => parameters.set(key, entry));
      const response = await webRequest<{ success: boolean; errorMessage?: string }>(
        `home/setSceneNumbering?${parameters}`,
      );
      if (!response.success)
        throw new Error(response.errorMessage ?? "Scene numbering could not be updated");
      return response;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.episodes({ slug }) }),
  });
  const form = useForm({
    defaultValues: {
      value: anime
        ? String(episode.scene?.absoluteNumber ?? episode.absoluteNumber ?? "")
        : `${episode.scene?.season ?? episode.season}x${episode.scene?.episode ?? episode.episode}`,
    },
    validators: {
      onChange: z.object({
        value: z
          .string()
          .regex(anime ? /^\d*$/ : /^(\d+x\d+)?$/, "Use the displayed numbering format"),
      }),
    },
    onSubmit: ({ value }) => update.mutate(value.value),
  });
  return (
    <form
      className="toolbar"
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      <form.Field name="value">
        {(field) => (
          <label className="field">
            {anime ? "Scene absolute number" : "Scene season × episode"}
            <input
              value={field.state.value}
              placeholder={anime ? "12" : "1x12"}
              onChange={(event) => field.handleChange(event.target.value)}
              aria-invalid={field.state.meta.errors.length > 0}
            />
            <span className="muted">Clear to reset the custom mapping.</span>
            {field.state.meta.errors.map((error, index) => (
              <span key={index} className="error">
                {error?.message}
              </span>
            ))}
          </label>
        )}
      </form.Field>
      <button type="submit" className="button secondary" disabled={update.isPending}>
        Save numbering
      </button>
      {update.error && (
        <p className="error" role="alert">
          {errorText(update.error)}
        </p>
      )}
      {update.isSuccess && <output>Scene numbering updated.</output>}
    </form>
  );
}
