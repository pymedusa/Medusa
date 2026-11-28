import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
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
  const [pending, setPending] = useState(action?.toUpperCase() ?? "");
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
        <div className="panel">
          <h2>
            Confirm{" "}
            {operations.find((item) => item.type === pending)?.label.toLowerCase() ??
              pending.toLowerCase().replaceAll("_", " ")}
          </h2>
          <p>
            {pending === "SHUTDOWN"
              ? "Medusa will stop. You will need to start it again on the server."
              : pending === "RESTART"
                ? "Active connections will close while Medusa restarts."
                : pending === "RESTOREFROMZIP"
                  ? "The selected backup will replace application data after a restart."
                  : "Run this operation now?"}
          </p>
          <div className="toolbar">
            <button
              type="button"
              className="button"
              disabled={mutation.isPending || !query.data}
              onClick={() => mutation.mutate(pending)}
            >
              Confirm
            </button>
            <button type="button" className="button secondary" onClick={() => setPending("")}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {(query.error || mutation.error) && (
        <p role="alert" className="error">
          {message(query.error ?? mutation.error)}
        </p>
      )}
      {mutation.isSuccess && (
        <p role="status" className="success">
          {mutation.data
            ? text(mutation.data).replace(/<[^>]*>/g, "")
            : "Operation accepted. Restart and shutdown operations may disconnect this page."}
        </p>
      )}
    </section>
  );
}
