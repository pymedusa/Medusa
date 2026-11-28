import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { webRequest } from "../../lib/api";
import type { ConfigObject } from "./configuration";

export function ShowNotificationForm({ show }: { show: ConfigObject }) {
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: (value: { emails: string; prowlAPIs: string }) =>
      webRequest<string>("home/saveShowNotifyList", {
        method: "POST",
        body: new URLSearchParams({ show: String(show.slug), ...value }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["show-notifications"] }),
  });
  const form = useForm({
    defaultValues: {
      emails: String(show.list ?? ""),
      prowlAPIs: String(show.prowl_notify_list ?? ""),
    },
    validators: { onSubmit: z.object({ emails: z.string(), prowlAPIs: z.string() }) },
    onSubmit: async ({ value }) => {
      await save.mutateAsync(value);
    },
  });
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      <form.Field name="emails">
        {(field) => (
          <label className="field">
            Email recipients
            <input
              value={field.state.value}
              onChange={(event) => field.handleChange(event.target.value)}
            />
            <small className="muted">Comma-separated addresses for this show.</small>
          </label>
        )}
      </form.Field>
      <form.Field name="prowlAPIs">
        {(field) => (
          <label className="field">
            Prowl API keys
            <input
              type="password"
              value={field.state.value}
              onChange={(event) => field.handleChange(event.target.value)}
              autoComplete="new-password"
            />
          </label>
        )}
      </form.Field>
      <button className="button" type="submit" disabled={save.isPending}>
        Save show notifications
      </button>
      {save.isError && (
        <p className="error" role="alert">
          {save.error.message}
        </p>
      )}
      {save.isSuccess && (
        <output>{save.data === "OK" ? "Show notifications saved." : save.data}</output>
      )}
    </form>
  );
}
