import { getPath, type ConfigObject } from "./configuration";
const patterns: Record<string, string> = {
  standard: "pattern",
  anime: "patternAnime",
  date: "patternAirByDate",
  sports: "patternSports",
};
export function namingPreviewParameters(config: ConfigObject, style: string): URLSearchParams {
  const naming = "postProcessing.naming.";
  const params = new URLSearchParams({
    pattern: String(getPath(config, naming + (patterns[style] ?? "pattern")) ?? ""),
  });
  if (style === "anime")
    params.set("anime_type", String(getPath(config, naming + "animeNamingType") ?? 1));
  if (style === "sports") params.set("sports", "1");
  if (style === "date") params.set("abd", "1");
  if (style === "standard" || style === "anime") {
    const multi = getPath(config, naming + (style === "anime" ? "animeMultiEp" : "multiEp"));
    if (multi !== undefined && multi !== "") params.set("multi", String(multi));
  }
  return params;
}
