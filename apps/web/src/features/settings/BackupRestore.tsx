import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { ServerPathInput } from "../../components/ServerPathInput";

export function BackupRestore({ mode = "backup" }: { mode?: string }) {
  const restoring = mode === "restore";
  const title = restoring ? "Restore" : "Backup";
  const queryClient = useQueryClient();
  const operation = useMutation({
    onSuccess: () => queryClient.invalidateQueries(),
    mutationFn: (body: { type: string; backupDir?: string; backupFile?: string }) =>
      api<{ result: string }>("system/operation", { method: "POST", body: JSON.stringify(body) }),
  });
  const form = useForm({
    defaultValues: { path: "" },
    validators: {
      onSubmit: z.object({
        path: z
          .string()
          .trim()
          .min(1, restoring ? "Choose a backup ZIP file." : "Choose a backup directory."),
      }),
    },
    onSubmit: ({ value }) =>
      operation.mutate(
        restoring
          ? { type: "RESTOREFROMZIP", backupFile: value.path }
          : { type: "BACKUPTOZIP", backupDir: value.path },
      ),
  });
  return (
    <form
      className="component-group"
      onSubmit={(event) => {
        event.preventDefault();
        void form.handleSubmit();
      }}
    >
      <div className="component-group-desc">
        <h3>{title}</h3>
        <p>
          <b>{title} your main database file and config.</b>
        </p>
      </div>
      <fieldset className="component-group-list">
        <legend className="sr-only">{title}</legend>
        <p>
          {restoring
            ? "Select the backup file you wish to restore:"
            : "Select the folder you wish to save your backup-file to:"}
        </p>
        <form.Field name="path">
          {(field) => (
            <ServerPathInput
              id={restoring ? "backupFile" : "backupDir"}
              label={restoring ? "Backup file" : "Backup directory"}
              title={restoring ? "Select backup file to restore" : "Select folder to save to"}
              value={field.state.value}
              onChange={field.handleChange}
              includeFiles={restoring}
              required
            />
          )}
        </form.Field>
        <button className="button config_submitter" type="submit" disabled={operation.isPending}>
          {title}
        </button>
        {operation.isPending && <output>Working… Large backups can take several minutes.</output>}
        {operation.isError && (
          <p className="error" role="alert">
            {operation.error.message}
          </p>
        )}
        {operation.isSuccess && (
          <output className="success">{operation.data.result.replace(/<[^>]*>/g, "")}</output>
        )}
      </fieldset>
    </form>
  );
}
