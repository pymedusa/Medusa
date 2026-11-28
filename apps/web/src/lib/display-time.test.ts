import { describe, it, expect } from "vitest";
import {
  absoluteDisplayDate,
  displayDate,
  formatClock,
  formatDuration,
  parseDisplayDate,
} from "./display-time";
import { vi } from "vitest";
describe("original footer display contracts", () => {
  it("uses milliseconds and keeps scheduler sentinels", () => {
    expect(formatDuration(43000)).toBe("0:00:43");
    expect(formatDuration(86401000)).toBe("1 day, 0:00:01");
    expect(formatDuration(null)).toBe("Disabled");
    expect(formatDuration(undefined)).toBe("??:??:??");
  });
  it("respects persisted date/time presets", () => {
    const now = new Date(2026, 10, 28, 13, 4, 5);
    expect(formatClock(now, "%d/%m/%Y", "%H:%M:%S")).toBe("28/11/2026 13:04:05");
    expect(formatClock(now)).toBe("11/28/2026 01:04:05 PM");
  });
});
describe("date display preferences", () => {
  const value = "2026-11-03T08:04:05-05:00";
  const preferences = {
    dateStyle: "%d/%m/%Y",
    timeStyle: "%I:%M:%S %p",
    timezoneDisplay: "network",
  };
  it("preserves network wall-clock time, trims only day/hour, and shows seconds on history", () => {
    expect(displayDate(value, preferences)).toBe("03/11/2026 08:04 AM");
    expect(displayDate(value, { ...preferences, trimZero: true })).toBe("3/11/2026 8:04 AM");
    expect(displayDate(value, { ...preferences, trimZero: true }, { seconds: true })).toBe(
      "3/11/2026 8:04:05 AM",
    );
  });
  it("converts network offsets to the browser's local instant when local is selected", () => {
    const date = new Date(value);
    expect(
      displayDate(value, { dateStyle: "%Y-%m-%d", timeStyle: "%H:%M", timezoneDisplay: "local" }),
    ).toBe(formatClock(date, "%Y-%m-%d", "%H:%M"));
    expect(displayDate(value, { ...preferences, timeStyle: "%H:%M:%S" })).toBe("03/11/2026 08:04");
  });
  it("formats fuzzy dates independently from the absolute tooltip and log precision", () => {
    const clock = vi.spyOn(Date, "now").mockReturnValue(new Date("2026-11-03T11:04:05Z").getTime());
    try {
      expect(displayDate(value, { ...preferences, fuzzyDating: true })).toBe("in 2 hours");
      expect(absoluteDisplayDate(value, preferences, { seconds: true })).toBe(
        "03/11/2026 08:04:05 AM",
      );
      expect(
        displayDate(
          value,
          { ...preferences, fuzzyDating: true },
          { absolute: true, seconds: true },
        ),
      ).toBe("03/11/2026 08:04:05 AM");
    } finally {
      clock.mockRestore();
    }
  });
  it("keeps calendar-only dates and legacy timestamps, and handles unknown dates", () => {
    expect(displayDate("20261103080405", { dateStyle: "%Y-%m-%d", timeStyle: "%H:%M:%S" })).toBe(
      "2026-11-03 08:04",
    );
    expect(displayDate("2026-11-03", { dateStyle: "%d/%m/%Y" }, { dateOnly: true })).toBe(
      "03/11/2026",
    );
    expect(parseDisplayDate(1793700000)?.getTime()).toBe(1793700000000);
    expect(displayDate(undefined)).toBe("");
    expect(displayDate("invalid")).toBe("");
  });
});

it("uses locale time without repeating the date when only time style is System Default", () => {
  const date = new Date("2026-11-03T08:04:05Z");
  const locale = new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "UTC",
  });
  const localeSeconds = new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
    timeZone: "UTC",
  });
  const preferences = { dateStyle: "%Y-%m-%d", timeStyle: "%x", timezoneDisplay: "network" };
  expect(absoluteDisplayDate("2026-11-03T08:04:05-05:00", preferences)).toBe(
    `2026-11-03 ${locale.format(date)}`,
  );
  expect(absoluteDisplayDate("2026-11-03T08:04:05-05:00", preferences, { seconds: true })).toBe(
    `2026-11-03 ${localeSeconds.format(date)}`,
  );
  const local = new Date(2026, 10, 3, 8, 4, 5);
  expect(formatClock(local, "%Y-%m-%d", "%x")).toBe(`2026-11-03 ${local.toLocaleTimeString()}`);
});
