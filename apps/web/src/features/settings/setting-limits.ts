import type { ConfigObject, FieldSpec } from "./configuration";

type NumericLimits = { min?: number; max?: number; step?: number };
const limits: Record<string, NumericLimits> = {
  "logs.nr": { min: 1 },
  "logs.size": { min: 0.5, step: 0.1 },
  "recommended.cache.purgeAfterDays": { min: 0 },
  showUpdateHour: { min: 0, max: 23 },
  indexerTimeout: { min: 10 },
  "plexFallBack.timeout": { min: 1 },
  updateFrequency: { min: 1 },
  "layout.fanartBackgroundOpacity": { min: 0.1, max: 1, step: 0.1 },
  "layout.comingEps.missedRange": { min: 7 },
  "webInterface.port": { min: 0 },
  "search.general.propersSearchDays": { min: 2, max: 7 },
  "search.general.backlogDays": { min: 1 },
  "search.general.usenetRetention": { min: 1 },
  "search.general.maxCacheAge": { min: 1 },
  "clients.rss.max_items": { min: 1, max: 500 },
  "clients.torrents.seedTime": { min: -1 },
  "postProcessing.autoPostprocessorFrequency": { min: 10 },
  "postProcessing.downloadHandler.torrentSeedRatio": { min: 0, max: 100, step: 0.1 },
  "subtitles.finderFrequency": { min: 1 },
  "notifiers.email.port": { min: 1 },
};
const minimums: Record<string, { path: string; fallback: number }> = {
  "search.general.backlogFrequency": { path: "search.general.minBacklogFrequency", fallback: 10 },
  "search.general.dailySearchFrequency": {
    path: "search.general.minDailySearchFrequency",
    fallback: 10,
  },
  "postProcessing.downloadHandler.frequency": {
    path: "postProcessing.downloadHandler.minFrequency",
    fallback: 5,
  },
};
export function numericSettingLimits(spec: FieldSpec, data: ConfigObject = {}): NumericLimits {
  const range = { ...limits[spec.path] };
  const minimum = minimums[spec.path];
  if (minimum) {
    const value = minimum.path
      .split(".")
      .reduce<unknown>(
        (node, key) => (node && typeof node === "object" ? (node as ConfigObject)[key] : undefined),
        data,
      );
    range.min = typeof value === "number" && Number.isFinite(value) ? value : minimum.fallback;
  }
  return {
    ...range,
    ...(spec.min === undefined ? {} : { min: spec.min }),
    ...(spec.max === undefined ? {} : { max: spec.max }),
    ...(spec.step === undefined ? {} : { step: spec.step }),
  };
}
