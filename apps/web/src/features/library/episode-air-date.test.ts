import { expect, it, vi } from "vitest";
import { episodeAirDate } from "./episode-air-date";
it("uses the configured date and time format without seconds in episode rows", () => {
  const value = new Date(2026, 10, 28, 14, 3, 37).toISOString();
  expect(episodeAirDate(value, { dateStyle: "%d/%m/%Y", timeStyle: "%I:%M:%S %p" })).toBe(
    "28/11/2026 02:03 PM",
  );
});
it("honors fuzzy dating and leaves unknown dates blank", () => {
  const clock = vi.spyOn(Date, "now").mockReturnValue(Date.UTC(2026, 10, 28, 14));
  try {
    expect(episodeAirDate("2026-11-28T16:00:00Z", { fuzzyDating: true })).toBe("in 2 hours");
    expect(episodeAirDate("invalid")).toBe("");
    expect(episodeAirDate(undefined)).toBe("");
  } finally {
    clock.mockRestore();
  }
});
