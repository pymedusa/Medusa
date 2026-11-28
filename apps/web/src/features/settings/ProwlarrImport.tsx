import { queryKeys } from "../../lib/query-keys";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { getPath, type ConfigObject } from "./configuration";

export function ProwlarrImport({ config }: { config: ConfigObject }) {
  const queryClient = useQueryClient();
  const connection = {
    url: getPath(config, "providers.prowlarr.url"),
    apikey: getPath(config, "providers.prowlarr.apikey"),
  };
  const discover = useQuery({
    queryKey: queryKeys.prowlarrIndexers({ url: connection.url }),
    enabled: false,
    queryFn: () =>
      api<ConfigObject[]>("providers/prowlarr/operation", {
        method: "POST",
        body: JSON.stringify({ type: "GETINDEXERS", ...connection }),
      }),
  });
  const add = useMutation({
    mutationFn: (indexer: ConfigObject) =>
      api("providers/prowlarr", {
        method: "POST",
        body: JSON.stringify({
          id: indexer.id,
          name: indexer.name,
          subType: indexer.protocol === "torrent" ? "torznab" : "newznab",
        }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["providers"] }),
  });
  return (
    <section className="panel">
      <h2>Import from Prowlarr</h2>
      <p>Save the Prowlarr connection settings, then select the indexers to add.</p>
      <button
        className="button secondary"
        type="button"
        disabled={discover.isFetching || !connection.url || !connection.apikey}
        onClick={() => {
          void discover.refetch();
        }}
      >
        {discover.isFetching ? "Loading…" : "Load Prowlarr indexers"}
      </button>
      {discover.isError && (
        <p className="error" role="alert">
          {discover.error.message}
        </p>
      )}
      {discover.data && (
        <ul>
          {discover.data.map((indexer) => (
            <li className="toolbar" key={String(indexer.id)}>
              <span>
                {String(indexer.name)} · {String(indexer.protocol)}
              </span>
              <button
                className="button secondary"
                type="button"
                disabled={add.isPending}
                onClick={() => add.mutate(indexer)}
              >
                Add indexer
              </button>
            </li>
          ))}
        </ul>
      )}
      {add.isError && (
        <p className="error" role="alert">
          {add.error.message}
        </p>
      )}
      {add.isSuccess && <output>Indexer added. Enable it in the provider list.</output>}
    </section>
  );
}
