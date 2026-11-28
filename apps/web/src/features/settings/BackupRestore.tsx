import { useState } from "react";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";

export function BackupRestore() {
  const [restoreConfirmed, setRestoreConfirmed] = useState(false);
  const queryClient = useQueryClient();
  const operation = useMutation({
    onSuccess: () => queryClient.invalidateQueries(),
    mutationFn: (body: { type: string; backupDir?: string; backupFile?: string }) =>
      api<{ result: string }>("system/operation", { method: "POST", body: JSON.stringify(body) }),
  });
  const backup = useForm({
    defaultValues: { path: "" },
    validators: {
      onSubmit: z.object({ path: z.string().trim().min(1, "Choose a backup directory.") }),
    },
    onSubmit: async ({ value }) => {
      await operation.mutateAsync({ type: "BACKUPTOZIP", backupDir: value.path });
    },
  });
  const restore = useForm({
    defaultValues: { path: "" },
    validators: {
      onSubmit: z.object({ path: z.string().trim().min(1, "Choose a backup ZIP file.") }),
    },
    onSubmit: async ({ value }) => {
      if (restoreConfirmed)
        await operation.mutateAsync({ type: "RESTOREFROMZIP", backupFile: value.path });
    },
  });
  return (
    <div className="settings-grid">
      <form
        className="panel"
        onSubmit={(event) => {
          event.preventDefault();
          void backup.handleSubmit();
        }}
      >
        <h2>Create a backup</h2>
        <p>Save your database and configuration as a ZIP archive on the server.</p>
        <backup.Field name="path">
          {(field) => (
            <label className="field">
              Server backup directory
              <input
                required
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                placeholder="/backups/medusa"
              />
            </label>
          )}
        </backup.Field>
        <button className="button" type="submit" disabled={operation.isPending}>
          Create backup
        </button>
      </form>
      <form
        className="panel"
        onSubmit={(event) => {
          event.preventDefault();
          void restore.handleSubmit();
        }}
      >
        <h2>Restore a backup</h2>
        <p>
          Restore an existing archive from the server. This replaces the current database and
          configuration.
        </p>
        <restore.Field name="path">
          {(field) => (
            <label className="field">
              Server backup ZIP file
              <input
                required
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                placeholder="/backups/medusa/backup.zip"
              />
            </label>
          )}
        </restore.Field>
        <label className="field">
          <input
            type="checkbox"
            checked={restoreConfirmed}
            onChange={(event) => setRestoreConfirmed(event.target.checked)}
          />{" "}
          I have a current backup and want to replace this installation’s data.
        </label>
        <button
          className="button"
          type="submit"
          disabled={operation.isPending || !restoreConfirmed}
        >
          Restore backup
        </button>
      </form>
      {operation.isPending && <output>Working… Large backups can take several minutes.</output>}
      {operation.isError && (
        <p className="error" role="alert">
          {operation.error.message}
        </p>
      )}
      {operation.isSuccess && (
        <output className="success">{operation.data.result.replace(/<[^>]*>/g, "")}</output>
      )}
    </div>
  );
}
