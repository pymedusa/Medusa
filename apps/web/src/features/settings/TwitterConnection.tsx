import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { webRequest } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";

export function TwitterConnection() {
  const client = useQueryClient();
  // This returns an ephemeral authorization URL, not a cached resource.
  // oxlint-disable-next-line react-doctor/query-mutation-missing-invalidation
  const request = useMutation({ mutationFn: () => webRequest<string>("home/twitterStep1") });
  const verify = useMutation({
    mutationFn: (key: string) =>
      webRequest<string>(`home/twitterStep2?${new URLSearchParams({ key })}`),
    onSuccess: () => refreshConfiguration(client),
  });
  const form = useForm({
    defaultValues: { key: "" },
    validators: {
      onSubmit: z.object({
        key: z.string().trim().min(1, "Enter the authorization key from Twitter."),
      }),
    },
    onSubmit: ({ value }) => verify.mutate(value.key.trim()),
  });
  const authorizationUrl =
    typeof request.data === "string" && /^https:\/\//.test(request.data) ? request.data : "";
  return (
    <section className="panel">
      <h2>Connect Twitter</h2>
      <button
        type="button"
        className="button secondary"
        disabled={request.isPending}
        onClick={() => request.mutate()}
      >
        Request Authorization
      </button>
      {authorizationUrl && (
        <p>
          <a href={authorizationUrl} target="_blank" rel="noopener noreferrer">
            Authorize Medusa on Twitter
          </a>
        </p>
      )}
      {request.isSuccess && !authorizationUrl && (
        <p role="alert">{request.data || "Twitter did not return an authorization URL."}</p>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void form.handleSubmit();
        }}
      >
        <form.Field name="key">
          {(field) => (
            <label className="field">
              Twitter authorization key
              <input
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                onBlur={field.handleBlur}
                required
              />
              {field.state.meta.errors.map((error) => (
                <span key={error?.message} className="error">
                  {error?.message}
                </span>
              ))}
            </label>
          )}
        </form.Field>
        <button type="submit" className="button secondary" disabled={verify.isPending}>
          Verify Key
        </button>
      </form>
      {(request.error || verify.error) && (
        <p role="alert" className="error">
          {(request.error || verify.error)?.message}
        </p>
      )}
      {verify.isSuccess && <output>{verify.data}</output>}
    </section>
  );
}
