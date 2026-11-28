import { SystemConfirmation } from "./SystemConfirmation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { jsonBody, message, text } from "./data";
import type { Row } from "./data";
const operations = [
  { type: "CHECKFORUPDATE", label: "Check for updates" },
  { type: "BACKUP", label: "Back up application" },
  { type: "UPDATE", label: "Install update" },
  { type: "RESTART", label: "Restart Medusa" },
  { type: "SHUTDOWN", label: "Shut down Medusa" },
];
export function SystemPage({ action }: { action?: string }) {
  const client = useQueryClient();
  const [pending, setPending] = useState(() => action?.toUpperCase() ?? "");
  const [backupDir, setBackupDir] = useState("");
  const [backupFile, setBackupFile] = useState("");
  const [branch, setBranch] = useState("");
  const query = useQuery({ queryKey: ["system-status"], queryFn: () => api<Row>("config/system") });
  const mutation = useMutation({
    mutationFn: (type: string) =>
      api<unknown>(
        "system/operation",
        jsonBody({ type, pid: query.data?.pid, backupDir, backupFile, branch }),
      ),
    onSuccess: () => {
      setPending("");
      void client.invalidateQueries({ queryKey: ["system-status"] });
    },
  });
  return (
    <section className="space-y-6">
      <div className="page-heading">
        <h1>System operations</h1>
        <p className="muted">
          Manage the Medusa service and create or restore application backups.
        </p>
      </div>
      <div className="panel">
        <div className="toolbar">
          {operations.map((operation) => (
            <button
              type="button"
              className="button secondary"
              key={operation.type}
              disabled={mutation.isPending || !query.data}
              onClick={() => setPending(operation.type)}
            >
              {operation.label}
            </button>
          ))}
        </div>
      </div>
      <div className="panel space-y-4">
        <h2>Backup and restore</h2>
        <label className="field">
          Backup folder on server
          <input value={backupDir} onChange={(event) => setBackupDir(event.target.value)} />
        </label>
        <button
          type="button"
          className="button secondary"
          disabled={!backupDir || mutation.isPending}
          onClick={() => setPending("BACKUPTOZIP")}
        >
          Create ZIP backup
        </button>
        <label className="field">
          Backup ZIP file on server
          <input value={backupFile} onChange={(event) => setBackupFile(event.target.value)} />
        </label>
        <button
          type="button"
          className="button secondary"
          disabled={!backupFile || mutation.isPending}
          onClick={() => setPending("RESTOREFROMZIP")}
        >
          Restore ZIP backup
        </button>
      </div>
      <div className="panel space-y-4">
        <h2>Release branch</h2>
        <p className="muted">Current branch: {text(query.data?.branch)}</p>
        <label className="field">
          New branch
          <input value={branch} onChange={(event) => setBranch(event.target.value)} />
        </label>
        <button
          type="button"
          className="button secondary"
          disabled={!branch || mutation.isPending}
          onClick={() => setPending("CHECKOUT_BRANCH")}
        >
          Change branch
        </button>
      </div>
      {pending && (
        <SystemConfirmation
          action={pending}
          label={
            operations.find((item) => item.type === pending)?.label ??
            pending.toLowerCase().replaceAll("_", " ")
          }
          disabled={mutation.isPending || !query.data}
          onConfirm={() => mutation.mutate(pending)}
          onCancel={() => setPending("")}
        />
      )}
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {mutation.isSuccess && (
        <output className="success">
          {mutation.data
            ? text(mutation.data).replace(/<[^>]*>/g, "")
            : "Operation accepted. Restart and shutdown operations may disconnect this page."}
        </output>
      )}
    </section>
  );
}
