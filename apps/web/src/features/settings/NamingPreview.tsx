import { useForm } from "@tanstack/react-form";
import { useMutation } from "@tanstack/react-query";
import { z } from "zod";
import { webRequest } from "../../lib/api";
import { getPath, type ConfigObject } from "./configuration";

export function NamingPreview({ config }: { config: ConfigObject }) {
  const preview = useMutation({
    mutationFn: async (value: { pattern: string; style: string }) => {
      const params = new URLSearchParams({ pattern: value.pattern });
      if (value.style === "anime")
        params.set(
          "anime_type",
          String(getPath(config, "postProcessing.naming.animeNamingType") ?? 1),
        );
      if (value.style === "sports") params.set("sports", "1");
      if (value.style === "date") params.set("abd", "1");
      const [sample, valid] = await Promise.all([
        webRequest<string>(`config/postProcessing/testNaming?${params}`),
        webRequest<string>(`config/postProcessing/isNamingValid?${params}`),
      ]);
      return { sample, valid };
    },
  });
  const form = useForm({
    defaultValues: {
      pattern: String(getPath(config, "postProcessing.naming.pattern") ?? ""),
      style: "standard",
    },
    validators: { onSubmit: z.object({ pattern: z.string().min(1), style: z.string() }) },
    onSubmit: async ({ value }) => {
      await preview.mutateAsync(value);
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
      <h2>Preview episode naming</h2>
      <form.Field name="pattern">
        {(field) => (
          <label className="field">
            Naming pattern
            <input
              value={field.state.value}
              required
              onChange={(event) => field.handleChange(event.target.value)}
            />
            <small className="muted">For example: %SN - S%0SE%0E - %EN</small>
          </label>
        )}
      </form.Field>
      <form.Field name="style">
        {(field) => (
          <label className="field">
            Show type
            <select
              value={field.state.value}
              onChange={(event) => field.handleChange(event.target.value)}
            >
              <option value="standard">Standard</option>
              <option value="anime">Anime</option>
              <option value="date">Air by date</option>
              <option value="sports">Sports</option>
            </select>
          </label>
        )}
      </form.Field>
      <button className="button secondary" type="submit" disabled={preview.isPending}>
        Preview naming
      </button>
      {preview.isError && (
        <p className="error" role="alert">
          {preview.error.message}
        </p>
      )}
      {preview.data && (
        <output>
          <strong>
            {preview.data.valid === "valid"
              ? "Valid pattern"
              : preview.data.valid === "seasonfolders"
                ? "Valid; season folders required"
                : "Invalid pattern"}
          </strong>
          <br />
          {preview.data.sample}
        </output>
      )}
    </form>
  );
}
