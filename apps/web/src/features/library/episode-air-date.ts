import { displayDate, type DatePreferences } from "../../lib/display-time";
export type EpisodeDateFormat = DatePreferences;
export function episodeAirDate(value: string | undefined, format: EpisodeDateFormat = {}) {
  return displayDate(value, format);
}
