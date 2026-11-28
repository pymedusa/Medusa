import { z } from "zod";
import { numericSettingLimits } from "./setting-limits";
import catalog from "./fields.json";

export type ConfigObject = Record<string, unknown>;
export type FieldSpec = {
  path: string;
  section: string;
  type: string;
  label: string;
  hint: string;
  group: string;
  options?: string[];
  tab?: string;
  order?: number;
  groupOrder?: number;
  id?: string;
  disabled?: boolean;
  readOnly?: boolean;
  secret?: boolean;
  scale?: number;
  optionLabels?: Record<string, string>;
  min?: number;
  max?: number;
  step?: number;
};
export const fields: FieldSpec[] = catalog;
export const formSchema = z.object({
  fields: z.record(z.string(), z.union([z.string(), z.boolean()])),
});
export type FormValues = z.infer<typeof formSchema>;
export function object(value: unknown): ConfigObject {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as ConfigObject)
    : {};
}
export function getPath(data: unknown, path: string): unknown {
  return path.split(".").reduce<unknown>((value, part) => object(value)[part], data);
}
export function setPath(data: ConfigObject, path: string, value: unknown): void {
  const parts = path.split(".");
  let target = data;
  parts.forEach((part, index) => {
    if (index === parts.length - 1) target[part] = value;
    else {
      if (!target[part]) target[part] = {};
      target = object(target[part]);
    }
  });
}
export function mergeSections(data: ConfigObject): ConfigObject {
  return {
    ...object(data.main),
    search: data.search,
    clients: data.clients,
    anime: data.anime,
    subtitles: data.subtitles,
    postProcessing: data.postprocessing,
    notifiers: data.notifiers,
    layout: data.layout,
    metadata: data.metadata,
  };
}
export function fieldKey(path: string): string {
  return path.replaceAll(".", "__");
}
export function displayName(value: string): string {
  return value
    .replaceAll(".", " · ")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replaceAll("_", " ");
}
export function initialValues(specs: FieldSpec[], data: ConfigObject): FormValues {
  return {
    fields: Object.fromEntries(
      specs.map((spec) => {
        const value = getPath(data, spec.path);
        return [
          fieldKey(spec.path),
          spec.path === "logs.custom"
            ? JSON.stringify(object(value))
            : spec.type === "boolean"
              ? Boolean(value)
              : Array.isArray(value)
                ? value.map(String).join("\n")
                : typeof value === "number" && spec.scale
                  ? String(value / spec.scale)
                  : String(value ?? ""),
        ];
      }),
    ),
  };
}
export function changedPatch(
  specs: FieldSpec[],
  values: FormValues,
  initial: FormValues,
  data: ConfigObject,
): ConfigObject {
  const patch: ConfigObject = {};
  for (const spec of specs) {
    if (spec.disabled || spec.readOnly) continue;
    const raw = values.fields[fieldKey(spec.path)];
    if (raw === initial.fields[fieldKey(spec.path)]) continue;
    let value: unknown = raw;
    if (spec.type === "integer" || spec.type === "number") {
      const schema = spec.type === "integer" ? z.coerce.number().int() : z.coerce.number();
      const checked = schema.safeParse(raw);
      if (!checked.success || String(raw).trim() === "")
        throw new Error(
          `${spec.label} must be a valid ${spec.type === "integer" ? "whole number" : "number"}.`,
        );
      const limits = numericSettingLimits(spec, data);
      if (limits.min !== undefined && checked.data < limits.min)
        throw new Error(`${spec.label} must be at least ${limits.min}.`);
      if (limits.max !== undefined && checked.data > limits.max)
        throw new Error(`${spec.label} must be at most ${limits.max}.`);
      value = checked.data * (spec.scale ?? 1);
    }
    if (spec.path === "logs.custom") {
      const levels = z
        .record(
          z.string(),
          z.union([
            z.literal(0),
            z.literal(10),
            z.literal(20),
            z.literal(30),
            z.literal(40),
            z.literal(50),
          ]),
        )
        .parse(JSON.parse(String(raw)));
      value = Object.entries(levels).map(([identifier, level]) => ({ identifier, level }));
    } else if (spec.type === "list") {
      const previous = getPath(data, spec.path);
      const items = String(raw)
        .split("\n")
        .map((item) => item.trim())
        .filter(Boolean);
      value =
        Array.isArray(previous) &&
        previous.length > 0 &&
        previous.every((item) => typeof item === "number")
          ? items.map((item) => z.coerce.number().parse(item))
          : items;
    }
    if (spec.path === "rootDirs" && Array.isArray(value) && value.length)
      value = [Number(value[0]), ...value.slice(1)];
    setPath(patch, spec.path, value);
  }
  return patch;
}
export const choices: Record<string, { value: string; label: string }[]> = {
  "layout.themeName": [
    { value: "dark", label: "Dark" },
    { value: "light", label: "Light" },
  ],
  "clients.torrents.method": [
    "blackhole",
    "rss",
    "deluge",
    "deluged",
    "downloadstation",
    "mlnet",
    "qbittorrent",
    "rtorrent",
    "transmission",
    "utorrent",
  ].map((value) => ({ value, label: value })),
  "clients.nzb.method": ["blackhole", "rss", "sabnzbd", "nzbget"].map((value) => ({
    value,
    label: value,
  })),
  "postProcessing.processMethod": ["copy", "move", "hardlink", "symlink", "reflink"].map(
    (value) => ({ value, label: value }),
  ),
  "postProcessing.processMethodTorrent": ["copy", "move", "hardlink", "symlink", "reflink"].map(
    (value) => ({ value, label: value }),
  ),
  "postProcessing.processMethodNzb": ["copy", "move", "hardlink", "symlink", "reflink"].map(
    (value) => ({ value, label: value }),
  ),
  defaultPage: ["home", "schedule", "history"].map((value) => ({ value, label: value })),
  cpuPreset: ["LOW", "NORMAL", "HIGH"].map((value) => ({ value, label: value })),
  "showDefaults.status": [
    { value: "5", label: "Skipped" },
    { value: "3", label: "Wanted" },
    { value: "7", label: "Ignored" },
  ],
  "showDefaults.statusAfter": [
    { value: "5", label: "Skipped" },
    { value: "3", label: "Wanted" },
    { value: "7", label: "Ignored" },
  ],
};
export function mergePatch(data: ConfigObject, patch: ConfigObject): ConfigObject {
  const result = { ...data };
  for (const [key, value] of Object.entries(patch))
    result[key] =
      value !== null && typeof value === "object" && !Array.isArray(value)
        ? mergePatch(object(data[key]), object(value))
        : value;
  return result;
}
