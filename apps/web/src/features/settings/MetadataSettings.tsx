import { api } from "../../lib/api";
import { ConfigurationForm } from "./ConfigurationForm";
import {
  displayName,
  mergePatch,
  object,
  type ConfigObject,
  type FieldSpec,
} from "./configuration";

export function MetadataSettings({ metadata }: { metadata: unknown }) {
  const providers = object(object(metadata).metadataProviders);
  const data: ConfigObject = {};
  const specs: FieldSpec[] = [];
  for (const [id, raw] of Object.entries(providers)) {
    const provider = object(raw);
    data[id] = Object.fromEntries(
      Object.entries(provider).filter(
        ([key, value]) => key === "name" || key === "id" || typeof value === "boolean",
      ),
    );
    for (const [name, value] of Object.entries(provider))
      if (typeof value === "boolean")
        specs.push({
          path: `${id}.${name}`,
          type: "boolean",
          section: "metadata",
          group: String(provider.name),
          label: displayName(name),
          hint: String(object(provider.example)[name] ?? "").replace(/<[^>]*>/g, ""),
          disabled: String(object(provider.example)[name] ?? "").includes("not supported"),
        });
  }
  return (
    <section>
      <h2>Metadata files and artwork</h2>
      <p>Choose which files Medusa writes for each media center.</p>
      <ConfigurationForm
        title="Metadata"
        specs={specs}
        data={data}
        onSave={(patch) =>
          api("config/main", {
            method: "PATCH",
            body: JSON.stringify({ metadata: { metadataProviders: mergePatch(data, patch) } }),
          })
        }
      />
    </section>
  );
}
