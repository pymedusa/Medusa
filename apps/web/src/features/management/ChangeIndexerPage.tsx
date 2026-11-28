import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fetchAll } from "../../lib/api";
import { jsonBody, message, slug, text } from "../activity/data";
import type { Row } from "../activity/data";
export function ChangeIndexerPage() {
  const client = useQueryClient();
  const shows = useQuery({
    queryKey: ["manage-shows"],
    queryFn: () => fetchAll<Row>("series?detailed=true"),
  });
  const mutation = useMutation({
    mutationFn: (data: { oldSlug: string; newSlug: string }) =>
      api("series/changeindexer", jsonBody(data)),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["manage-shows"] });
      void client.invalidateQueries({ queryKey: ["system-status"] });
    },
  });
  const form = useForm({
    defaultValues: { oldSlug: "", indexer: "tvdb", identifier: "" },
    onSubmit: async ({ value }) => {
      await mutation.mutateAsync({
        oldSlug: value.oldSlug,
        newSlug: value.indexer + value.identifier,
      });
    },
  });
  return (
    <section>
      <div className="page-heading">
        <h1>Change metadata indexer</h1>
        <p className="muted">
          Move an existing show to its matching identifier on another metadata service.
        </p>
      </div>
      <form
        className="panel space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          void form.handleSubmit();
        }}
      >
        <form.Field name="oldSlug">
          {(field) => (
            <label className="field">
              Show
              <select
                required
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
              >
                <option value="">Choose a show</option>
                {shows.data?.map((show) => (
                  <option key={slug(show)} value={slug(show)}>
                    {text(show.title)} ({slug(show)})
                  </option>
                ))}
              </select>
            </label>
          )}
        </form.Field>
        <form.Field name="indexer">
          {(field) => (
            <label className="field">
              New indexer
              <select
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
              >
                <option value="tvdb">TheTVDB</option>
                <option value="tvmaze">TVmaze</option>
                <option value="tmdb">TMDB</option>
              </select>
            </label>
          )}
        </form.Field>
        <form.Field name="identifier">
          {(field) => (
            <label className="field">
              Show ID on the new indexer
              <input
                required
                inputMode="numeric"
                pattern="[0-9]+"
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
              />
            </label>
          )}
        </form.Field>
        <button className="button" type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? "Queuing change…" : "Queue indexer change"}
        </button>
        {(shows.error || mutation.error) && (
          <p role="alert" className="error">
            {message(shows.error ?? mutation.error)}
          </p>
        )}
        {mutation.isSuccess && (
          <output className="success">
            Indexer change queued. Follow its progress on the system status page.
          </output>
        )}
      </form>
    </section>
  );
}
