import { describe, it, expect } from "vitest";
import { formatClock, formatDuration } from "./display-time";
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
