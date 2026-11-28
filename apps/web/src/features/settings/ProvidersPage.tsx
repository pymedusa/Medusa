import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { AddProvider } from "./AddProvider";
import { ProviderEditor } from "./ProviderEditor";
import { object, type ConfigObject } from "./configuration";

export function ProvidersPage() {
  const queryClient = useQueryClient();
  const providers = useQuery({
    queryKey: ["providers"],
    queryFn: () => api<ConfigObject[]>("providers"),
  });
  const [selected, setSelected] = useState("");
  const [filter, setFilter] = useState("");
  const [deleteConfirmed, setDeleteConfirmed] = useState(false);
  const save = useMutation({
    mutationFn: (rows: ConfigObject[]) =>
      api("providers", { method: "POST", body: JSON.stringify({ providers: rows }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["providers"] }),
  });
  const test = useMutation({
    mutationFn: (id: string) =>
      api<string>("providers/internal/operation", {
        method: "POST",
        body: JSON.stringify({ type: "TESTPROVIDER", providerId: id }),
      }),
  });
  const remove = useMutation({
    mutationFn: (row: ConfigObject) =>
      api(`providers/${String(row.subType)}/${String(row.id)}`, { method: "DELETE" }),
    onSuccess: async () => {
      setSelected("");
      setDeleteConfirmed(false);
      await queryClient.invalidateQueries({ queryKey: ["providers"] });
    },
  });
  if (providers.isPending) return <output>Loading search providers…</output>;
  if (providers.isError)
    return (
      <p role="alert" className="error">
        {providers.error.message}
      </p>
    );
  const rows = providers.data;
  const current = rows.find((row) => row.id === selected);
  const move = (index: number, delta: number) => {
    const next = [...rows];
    const row = next.splice(index, 1)[0];
    if (row) next.splice(index + delta, 0, row);
    save.mutate(next);
  };
  return (
    <>
      <section className="panel">
        <h2>Search providers</h2>
        <p>
          Enabled providers are searched in priority order. Connection details are saved separately.
        </p>
        <label className="field">
          Filter providers
          <input type="search" value={filter} onChange={(event) => setFilter(event.target.value)} />
        </label>
        <ol className="provider-list">
          {rows.map(
            (row, index) =>
              String(row.name).toLowerCase().includes(filter.toLowerCase()) && (
                <li className="toolbar" key={String(row.id)}>
                  <label>
                    <input
                      type="checkbox"
                      checked={Boolean(object(row.config).enabled)}
                      disabled={save.isPending}
                      onChange={(event) =>
                        save.mutate(
                          rows.map((item) =>
                            item.id === row.id
                              ? {
                                  ...item,
                                  config: { ...object(item.config), enabled: event.target.checked },
                                }
                              : item,
                          ),
                        )
                      }
                    />{" "}
                    {String(row.name)}
                  </label>
                  <span className="muted">{String(row.type)}</span>
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => {
                      setSelected(String(row.id));
                      setDeleteConfirmed(false);
                    }}
                  >
                    Configure
                  </button>
                  <button
                    type="button"
                    className="button secondary"
                    aria-label={`Move ${String(row.name)} earlier`}
                    disabled={index === 0 || save.isPending}
                    onClick={() => move(index, -1)}
                  >
                    Up
                  </button>
                  <button
                    type="button"
                    className="button secondary"
                    aria-label={`Move ${String(row.name)} later`}
                    disabled={index === rows.length - 1 || save.isPending}
                    onClick={() => move(index, 1)}
                  >
                    Down
                  </button>
                </li>
              ),
          )}
        </ol>
        {save.isError && (
          <p className="error" role="alert">
            {save.error.message}
          </p>
        )}
        {save.isSuccess && <output>Provider preferences saved.</output>}
      </section>
      {current && (
        <section className="panel">
          <h2>{String(current.name)}</h2>
          <ProviderEditor key={String(current.id)} provider={current} />
          <div className="toolbar">
            <button
              className="button secondary"
              type="button"
              disabled={test.isPending}
              onClick={() => test.mutate(String(current.id))}
            >
              {test.isPending ? "Testing…" : "Test provider"}
            </button>
            {["newznab", "torznab", "torrentrss"].includes(String(current.subType)) &&
              !current.default && (
                <>
                  <label>
                    <input
                      type="checkbox"
                      checked={deleteConfirmed}
                      onChange={(event) => setDeleteConfirmed(event.target.checked)}
                    />{" "}
                    Confirm removal
                  </label>
                  <button
                    className="button secondary"
                    type="button"
                    disabled={!deleteConfirmed || remove.isPending}
                    onClick={() => remove.mutate(current)}
                  >
                    Remove provider
                  </button>
                </>
              )}
          </div>
          {test.isError && (
            <p className="error" role="alert">
              {test.error.message}
            </p>
          )}
          {test.isSuccess && <output>{String(test.data)}</output>}
          {remove.isError && (
            <p className="error" role="alert">
              {remove.error.message}
            </p>
          )}
        </section>
      )}
      <AddProvider />
    </>
  );
}
