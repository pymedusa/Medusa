import { DisplayDate } from "../../components/DisplayDate";
import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { DataTable } from "./DataTable";
import { jsonBody, message, rows, record, text } from "./data";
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
  const mutation = useMutation({
    mutationFn: (body: unknown) => api<Row>("postprocess", jsonBody(body)),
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
      proc_dir: "",
      process_method: "copy",
      force: false,
      is_priority: false,
      delete_on: false,
      failed: false,
      ignore_subs: false,
    },
    onSubmit: async ({ value }) => {
      await mutation.mutateAsync({ ...value, proc_type: "manual" });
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
          void form.handleSubmit();
        }}
      >
        <form.Field name="proc_dir">
          {(field) => (
            <label className="field">
              Source folder
              <input
                required
                value={field.state.value}
                onChange={(event) => field.handleChange(event.target.value)}
                placeholder="/downloads/completed"
              />
            </label>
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
                {["copy", "move", "hardlink", "symlink"].map((method) => (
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
                  checked={field.state.value}
                  onChange={(event) => field.handleChange(event.target.checked)}
                />
                {toggle.label}
              </label>
            )}
          </form.Field>
        ))}
        <button className="button" type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? "Queuing…" : "Start processing"}
        </button>
        {mutation.error && (
          <p role="alert" className="error">
            {message(mutation.error)}
          </p>
        )}
        {mutation.isSuccess && <output className="success">{text(mutation.data?.message)}</output>}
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
