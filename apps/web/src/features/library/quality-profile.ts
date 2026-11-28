export interface QualityDefinition {
  value: number;
  name: string;
  key?: string;
}
export interface ShowQualityProfile {
  allowed: number[];
  preferred: number[];
}
export function combineQualityProfile({ allowed, preferred }: ShowQualityProfile): number {
  const combine = (values: number[]) => values.reduce((mask, value) => mask | value, 0);
  return (combine(allowed) | (combine(preferred) << 16)) >>> 0;
}
export function splitQualityProfile(
  value: number,
  qualities: QualityDefinition[],
): ShowQualityProfile {
  const included = (mask: number) =>
    qualities
      .filter((quality) => quality.value > 0 && (mask & quality.value) === quality.value)
      .map((quality) => quality.value);
  return { allowed: included(value & 0xffff), preferred: included(value >>> 16) };
}
export function qualityProfilePreset(profile: ShowQualityProfile, presets: QualityDefinition[]) {
  const value = combineQualityProfile(profile);
  return presets.find((preset) => preset.value === value);
}
