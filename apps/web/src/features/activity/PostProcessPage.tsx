import { ServerPathInput } from "../../components/ServerPathInput";
import { DisplayDate } from "../../components/DisplayDate";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, webRequest } from "../../lib/api";
import { DataTable } from "./DataTable";
import { message, rows, record, text } from "./data";
import type { Row } from "./data";
const fields = [
  { key: "name", label: "Task" },
  { key: "config.path", label: "Path" },
  { key: "inProgress", label: "In progress" },
  {
    key: "startTime",
    label: "Started",
    render: (row: Row) => <DisplayDate value={row.startTime} />,
  },
];
const toggles = [
  { key: "ignore_subs", label: "Skip associated subtitles check" },
  { key: "force", label: "Process files that were already processed" },
  { key: "is_priority", label: "Replace existing files, even at higher quality" },
  { key: "delete_on", label: "Delete source files and folders after processing" },
  { key: "failed", label: "Mark this download as failed" },
] as const;
export function PostProcessPage() {
  const client = useQueryClient();
  const config = useQuery({
    queryKey: ["postprocess-settings"],
    queryFn: () => api<Row>("config/postprocessing"),
  });
  const search = useQuery({
    queryKey: ["search-settings"],
    queryFn: () => api<Row>("config/search"),
  });
  const mutation = useMutation({
    mutationFn: async ({ body, runSync }: { body: Row; runSync: boolean }) => {
      const params = new URLSearchParams(
        Object.entries({ ...body, ...(runSync ? { run_sync: true } : { run_async: true }) }).map(
          ([key, value]) => [key, String(value)],
        ),
      );
      const result = await webRequest<Row>("home/postprocess/processEpisode", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: params.toString(),
      });
      if (result.status === "error" || result.status === "failed")
        throw new Error(text(result.message));
      return result;
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["postprocess-queue"] });
    },
  });
  const queue = useQuery({
    queryKey: ["postprocess-queue"],
    queryFn: () => api<unknown>("postprocess"),
    refetchInterval: 5000,
  });
  const form = useForm({
    defaultValues: {
      proc_dir: String(config.data?.showDownloadDir ?? ""),
      process_method: String(config.data?.processMethod ?? "copy"),
      force: false,
      is_priority: false,
      delete_on: false,
      failed: false,
      ignore_subs: false,
    },
    onSubmitMeta: { runSync: false },
    onSubmit: async ({ value, meta }) => {
      await mutation.mutateAsync({
        body: { ...value, proc_type: "manual" },
        runSync: meta.runSync,
      });
      void queue.refetch();
    },
  });
  const queueItems = Array.isArray(queue.data)
    ? rows(queue.data)
    : queue.data
      ? [record(queue.data)]
      : [];
  return (
    <section className="space-y-6">
      <div className="page-heading">
        <h1>Manual Post-Processing</h1>
        <p className="muted">Import downloaded episodes from a folder on the Medusa server.</p>
      </div>
      <form
        className="panel space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          const submitter = (event.nativeEvent as SubmitEvent)
            .submitter as HTMLButtonElement | null;
          void form.handleSubmit({ runSync: submitter?.value === "sync" }).catch(() => {});
        }}
      >
        <form.Field name="proc_dir">
          {(field) => (
            <div className="field">
              <label htmlFor="postprocess-folder">Source folder</label>
              <ServerPathInput
                id="postprocess-folder"
                label="Source folder"
                required
                value={field.state.value}
                onChange={field.handleChange}
                onBlur={field.handleBlur}
              />
            </div>
          )}
        </form.Field>
        <form.Field name="process_method">
          {(field) => (
            <label className="field">
              Process method
              <select
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
              >
                {[
                  "copy",
                  "move",
                  "hardlink",
                  "symlink",
                  "keeplink",
                  ...(config.data?.reflinkAvailable ? ["reflink"] : []),
                ].map((method) => (
                  <option key={method}>{method}</option>
                ))}
              </select>
            </label>
          )}
        </form.Field>
        {toggles.map((toggle) => (
          <form.Field key={toggle.key} name={toggle.key}>
            {(field) => (
              <label className="flex items-center gap-3">
                <input
                  type="checkbox"
                  disabled={
                    (toggle.key === "failed" &&
                      !record(record(search.data?.general).failedDownloads).enabled) ||
                    (toggle.key === "ignore_subs" && !config.data?.ignoreSubs)
                  }
                  checked={field.state.value}
                  onChange={(event) => field.handleChange(event.target.checked)}
                />
                {toggle.label}
              </label>
            )}
          </form.Field>
        ))}
        <div className="toolbar">
          <button
            className="button"
            type="submit"
            value="sync"
            disabled={mutation.isPending || config.isPending}
          >
            Process
          </button>
          <button
            className="button"
            type="submit"
            value="async"
            disabled={mutation.isPending || config.isPending}
          >
            Process Async
          </button>
          {mutation.isPending && <output>Processing…</output>}
        </div>
        {(config.error || search.error) && (
          <p role="alert" className="error">
            {message(config.error ?? search.error)}
          </p>
        )}
        {mutation.error && (
          <p role="alert" className="error">
            {message(mutation.error)}
          </p>
        )}
        {mutation.isSuccess &&
          (Array.isArray(mutation.data?.output) ? (
            <pre className="whitespace-pre-wrap">{mutation.data.output.map(text).join("\n")}</pre>
          ) : (
            <output className="success">{text(mutation.data?.message)}</output>
          ))}
      </form>
      {queue.error && (
        <p role="alert" className="error">
          {message(queue.error)}
        </p>
      )}
      <h2>Processing activity</h2>
      <DataTable data={queueItems} fields={fields} caption="Processing tasks" />
      {queueItems.map((item) => (
        <details
          className="panel"
          key={String(item.identifier ?? record(item.config).path ?? item.name)}
        >
          <summary>Output: {text(record(item.config).path ?? item.name)}</summary>
          <pre className="whitespace-pre-wrap break-words text-sm">
            {Array.isArray(item.output)
              ? item.output.map(text).join("\n")
              : text(item.output ?? item.logs)}
          </pre>
        </details>
      ))}
    </section>
  );
}
