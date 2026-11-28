import { queryKeys } from "../../lib/query-keys";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { object, type ConfigObject } from "./configuration";
import { useConfiguration } from "./useConfiguration";
export function SystemInformation() {
  const query = useQuery({
    queryKey: queryKeys.configuration({ section: "system" }),
    queryFn: () => api<ConfigObject>("config/system"),
  });
  const configuration = useConfiguration();
  const main = object(configuration.data?.main);
  if (query.isPending) return <output>Loading system information…</output>;
  if (query.isError)
    return (
      <p className="error" role="alert">
        {query.error.message}
      </p>
    );
  const system = query.data;
  const rows = [
    ["Python Version", "pythonVersion"],
    ["SSL Version", "sslVersion"],
    ["OS", "os"],
    ["Locale", "locale"],
    ["Timezone", "timezone"],
    ["User", "localUser"],
    ["Program Folder", "programDir"],
    ["Config File", "configFile"],
    ["Database File", "dbPath"],
    ["Cache Folder", "cacheDir"],
    ["Log Folder", "logDir"],
    ["Ffprobe version", "ffprobeVersion"],
  ];
  return (
    <table className="infoTable">
      <tbody>
        <tr>
          <th scope="row">Medusa Info:</th>
          <td>
            Branch: {String(system.branch ?? "Unknown")}
            <br />
            Commit: {String(system.commitHash ?? "Unknown")}
            <br />
            Version: {String(system.release ?? "Unknown")}
            <br />
            Database: {String(object(system.databaseVersion).major ?? "")}.
            {String(object(system.databaseVersion).minor ?? "")}
          </td>
        </tr>
        {rows.map(([label, key]) => (
          <tr key={key}>
            <th scope="row">{label}:</th>
            <td>{String(system[key ?? ""] ?? "Unknown")}</td>
          </tr>
        ))}
        {Array.isArray(system.appArgs) && (
          <tr>
            <th scope="row">Arguments:</th>
            <td>
              <pre>{system.appArgs.join(" ")}</pre>
            </td>
          </tr>
        )}
        {[
          ["Website", object(main.git).url],
          ["Wiki", main.wikiUrl],
          ["Source", main.sourceUrl],
        ].map(([label, url]) => (
          <tr key={String(label)}>
            <th scope="row">{String(label)}:</th>
            <td>
              {typeof url === "string" && /^https?:\/\//.test(url) ? (
                <a href={url} target="_blank" rel="noreferrer">
                  {url}
                </a>
              ) : (
                "Unknown"
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
