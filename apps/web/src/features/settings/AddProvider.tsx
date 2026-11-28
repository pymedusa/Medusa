import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";

const schema = z.object({
  kind: z.string(),
  name: z.string().trim().min(1),
  url: z.url(),
  apikey: z.string(),
  cookies: z.string(),
  titleTag: z.string(),
});
export function AddProvider({ kind }: { kind?: string }) {
  const queryClient = useQueryClient();
  const add = useMutation({
    mutationFn: (value: z.infer<typeof schema>) =>
      api(`providers/${value.kind}`, {
        method: "POST",
        body: JSON.stringify({
          name: value.name,
          url: value.url,
          apikey: value.apikey,
          cookies: { values: value.cookies },
          titleTag: value.titleTag,
        }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["providers"] }),
  });
  const form = useForm({
    defaultValues: {
      kind: kind ?? "torznab",
      name: "",
      url: "",
      apikey: "",
      cookies: "",
      titleTag: "title",
    },
    validators: { onSubmit: schema },
    onSubmit: async ({ value }) => {
      add.mutate(value);
    },
  });
  return (
    <details className="panel" open={Boolean(kind)}>
      <summary>Add a custom provider</summary>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void form.handleSubmit();
        }}
      >
        {!kind && (
          <form.Field name="kind">
            {(field) => (
              <label className="field">
                Provider type
                <select
                  value={field.state.value}
                  onChange={(event) => field.handleChange(event.target.value)}
                >
                  <option value="torznab">Torznab</option>
                  <option value="newznab">Newznab</option>
                  <option value="torrentrss">Torrent RSS</option>
                </select>
              </label>
            )}
          </form.Field>
        )}
        {(["name", "url", "apikey", "cookies", "titleTag"] as const).map((name) => (
          <form.Field key={name} name={name}>
            {(field) => (
              <label className="field">
                {
                  {
                    name: "Provider name",
                    url: "Provider URL",
                    apikey: "API key (Newznab / Torznab)",
                    cookies: "Cookies (RSS)",
                    titleTag: "Title tag (RSS)",
                  }[name]
                }
                <input
                  required={name === "name" || name === "url"}
                  type={
                    name === "url"
                      ? "url"
                      : name === "apikey" || name === "cookies"
                        ? "password"
                        : "text"
                  }
                  value={field.state.value}
                  onChange={(event) => field.handleChange(event.target.value)}
                  onBlur={field.handleBlur}
                  aria-invalid={!field.state.meta.isValid}
                />
                {field.state.meta.errors.length > 0 && (
                  <small className="error">
                    {field.state.meta.errors.map((error) => error?.message).join(" ")}
                  </small>
                )}
              </label>
            )}
          </form.Field>
        ))}
        <button className="button" type="submit" disabled={add.isPending}>
          Add provider
        </button>
        {add.isError && (
          <p role="alert" className="error">
            {add.error.message}
          </p>
        )}
        {add.isSuccess && (
          <output className="success">Provider added. Enable it in the provider list.</output>
        )}
      </form>
    </details>
  );
}
