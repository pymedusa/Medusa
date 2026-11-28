import { useForm } from "@tanstack/react-form";
import { useMutation } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { AppLink } from "../../components/AppLink";
import { object, type ConfigObject } from "./configuration";
export function GuessitTest() {
  const test = useMutation({
    mutationFn: (release: string) =>
      api<ConfigObject>(`guessit?${new URLSearchParams({ release })}`),
  });
  const form = useForm({
    defaultValues: { release: "" },
    validators: { onSubmit: z.object({ release: z.string().min(1) }) },
    onSubmit: ({ value }) => test.mutate(value.release),
  });
  const show = object(test.data?.show);
  return (
    <form
      className="panel"
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      <h3>Test Guessit</h3>
      <form.Field name="release">
        {(field) => (
          <label className="field">
            Release Name
            <input
              required
              value={field.state.value}
              onChange={(event) => field.handleChange(event.target.value)}
            />
          </label>
        )}
      </form.Field>
      {show.title ? (
        <p>
          Matched to show:{" "}
          <AppLink href={`/home/displayShow?showslug=${String(object(show.id).slug)}`}>
            {String(show.title)}
          </AppLink>
        </p>
      ) : null}
      {test.data && (
        <>
          <h4>Enriched parsed result</h4>
          <pre>{JSON.stringify(test.data.parse, null, 4)}</pre>
          <h4>Guessit result</h4>
          <pre>{JSON.stringify(test.data.vanillaGuessit, null, 4)}</pre>
          {test.data.error ? <p className="error">{String(test.data.error)}</p> : null}
        </>
      )}
      {test.isError && (
        <p className="error" role="alert">
          {test.error.message}
        </p>
      )}
      <button className="button config_submitter" type="submit" disabled={test.isPending}>
        Test Release Name
      </button>
    </form>
  );
}
