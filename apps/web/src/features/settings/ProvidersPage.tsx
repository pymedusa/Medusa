import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { AddProvider } from "./AddProvider";
import { ProviderEditor } from "./ProviderEditor";
import { ProviderPriorities } from "./ProviderPriorities";
import { ProviderActions } from "./ProviderActions";
import { object, type ConfigObject } from "./configuration";
const kinds: Record<string, string> = {
  custom_newznab_providers: "newznab",
  custom_torrent_providers: "torrentrss",
  custom_torznab_providers: "torznab",
};
export function ProvidersPage({ tab = "provider_priorities" }: { tab?: string }) {
  const query = useQuery({
    queryKey: ["providers"],
    queryFn: () => api<ConfigObject[]>("providers"),
  });
  const [selected, setSelected] = useState("");
  if (query.isPending) return <output>Loading providers…</output>;
  if (query.isError)
    return (
      <p role="alert" className="error">
        {query.error.message}
      </p>
    );
  if (tab === "provider_priorities") return <ProviderPriorities providers={query.data} />;
  const kind = kinds[tab];
  const available = kind ? query.data.filter((row) => row.subType === kind) : query.data;
  const current =
    available.find((row) => row.id === selected) ??
    available.find((row) => object(row.config).enabled);
  return (
    <section className="panel">
      <label className="field">
        Select Provider
        <select
          value={selected || String(current?.id ?? "")}
          onChange={(event) => setSelected(event.target.value)}
        >
          <option value="">Select provider</option>
          {available.map((row) => (
            <option key={String(row.id)} value={String(row.id)}>
              {String(row.name)}
            </option>
          ))}
        </select>
      </label>
      {current && (
        <>
          <ProviderEditor key={String(current.id)} provider={current} />
          <ProviderActions key={`actions-${String(current.id)}`} provider={current} />
        </>
      )}
      {kind && <AddProvider kind={kind} />}
    </section>
  );
}
