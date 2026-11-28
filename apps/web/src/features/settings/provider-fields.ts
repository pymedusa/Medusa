import { displayName, type FieldSpec } from "./configuration";
const details: Record<string, Partial<FieldSpec>> = {
  apikey: { label: "API key", secret: true },
  digest: { label: "Digest", secret: true },
  pin: { label: "Pin", secret: true },
  pid: { label: "Pid", secret: true },
  "cookies.values": { label: "Cookies" },
  minseed: { label: "Minimum seeders", type: "integer", min: 0 },
  minleech: { label: "Minimum leechers", type: "integer", min: 0 },
  ratio: {
    label: "Seed ratio",
    type: "number",
    min: -1,
    step: 0.1,
    hint: "-1 disables the provider-specific ratio; 0 performs the configured action without waiting for seeding. Otherwise this overrides the global seed ratio.",
  },
  "search.mode": {
    label: "Backlog search mode",
    options: ["sponly", "eponly"],
    optionLabels: { sponly: "Season packs only", eponly: "Episodes only" },
  },
  "search.fallback": {
    label: "Search fallback",
    hint: "If a complete-season search returns no results, try the opposite search mode.",
  },
  "search.daily.enabled": { label: "Enable daily searches" },
  "search.backlog.enabled": { label: "Enable backlog searches" },
  "search.manual.enabled": { label: "Enable manual searches" },
  "search.delay.enabled": { label: "Enable search delay" },
  "search.delay.duration": { label: "Search delay (hours)", type: "number", step: 0.5, scale: 60 },
  sorting: { label: "Sorting results by", options: ["last", "seeders", "leechers"] },
};
export function providerField(path: string, value: unknown, providerType: unknown): FieldSpec {
  return {
    path,
    section: "provider",
    group: path.includes(".") ? displayName(path.split(".")[0] ?? "") : "Connection",
    label: displayName(path.split(".").at(-1) ?? path),
    hint: "",
    type:
      typeof value === "boolean"
        ? "boolean"
        : typeof value === "number"
          ? "number"
          : Array.isArray(value)
            ? "list"
            : "string",
    ...details[path],
    ...(path === "search.delay.duration" && providerType === "nzb" ? { min: 0.5 } : {}),
  };
}
