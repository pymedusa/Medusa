import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { displayName, object, type ConfigObject } from "./configuration";

export function SystemInformation() {
  const info = useQuery({
    queryKey: ["configuration", "system"],
    queryFn: () => api<ConfigObject>("config/system"),
  });
  if (info.isPending) return <output>Loading system information…</output>;
  if (info.isError)
    return (
      <p className="error" role="alert">
        {info.error.message}
      </p>
    );
  return (
    <section className="panel">
      <h2>Installation</h2>
      <dl className="information-grid">
        {Object.entries(info.data)
          .filter(([, value]) => typeof value === "string" || typeof value === "number")
          .map(([key, value]) => (
            <div key={key}>
              <dt>{displayName(key)}</dt>
              <dd className="break-anywhere">{String(value)}</dd>
            </div>
          ))}
      </dl>
      <h2>Database</h2>
      <p>
        Version {String(object(info.data.databaseVersion).major ?? "")}.
        {String(object(info.data.databaseVersion).minor ?? "")}
      </p>
      <button
        className="button secondary"
        type="button"
        onClick={() => {
          void info.refetch();
        }}
      >
        Refresh information
      </button>
    </section>
  );
}
