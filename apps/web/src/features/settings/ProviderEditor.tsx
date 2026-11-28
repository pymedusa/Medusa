import { api } from "../../lib/api";
import { ConfigurationForm } from "./ConfigurationForm";
import {
  displayName,
  mergePatch,
  object,
  type ConfigObject,
  type FieldSpec,
} from "./configuration";

const writable = new Set([
  "url",
  "username",
  "password",
  "apikey",
  "search.mode",
  "search.fallback",
  "search.daily.enabled",
  "search.backlog.enabled",
  "search.manual.enabled",
  "search.delay.enabled",
  "search.delay.duration",
  "catIds",
  "customUrl",
  "minseed",
  "minleech",
  "ratio",
  "digest",
  "hash",
  "passkey",
  "pin",
  "pid",
  "confirmed",
  "ranked",
  "sorting",
  "freeleech",
  "cookies.values",
  "titleTag",
]);
export function ProviderEditor({ provider }: { provider: ConfigObject }) {
  const config = object(provider.config);
  const specs: FieldSpec[] = [];
  const visit = (data: ConfigObject, prefix = "") => {
    for (const [name, value] of Object.entries(data)) {
      const path = prefix ? `${prefix}.${name}` : name;
      if (value !== null && typeof value === "object" && !Array.isArray(value))
        visit(object(value), path);
      else if (writable.has(path))
        specs.push({
          path,
          section: "provider",
          group: path.includes(".") ? displayName(path.split(".")[0] ?? "") : "Connection",
          label: displayName(name),
          hint: "",
          type:
            typeof value === "boolean"
              ? "boolean"
              : typeof value === "number"
                ? "number"
                : Array.isArray(value)
                  ? "list"
                  : "string",
        });
    }
  };
  visit(config);
  return (
    <ConfigurationForm
      specs={specs}
      data={config}
      title={String(provider.name)}
      onSave={(patch) =>
        api(`providers/${String(provider.id)}`, {
          method: "PATCH",
          body: JSON.stringify(mergePatch(config, patch)),
        })
      }
    />
  );
}
