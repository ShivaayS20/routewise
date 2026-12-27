import { describe, expect, it } from "vitest";
import { formatDistance, formatDuration, formatRuntime, formatTime } from "./format";

describe("formatTime", () => {
  it.each([
    [0, "08:00"],
    [75.4, "09:15"],
    [59.6, "09:00"],
    [16 * 60, "00:00"],
  ])("adds %d minutes to the scenario start", (minutes, expected) => {
    expect(formatTime(minutes, "08:00:00")).toBe(expected);
  });

  it("shows elapsed time when the scenario has no clock", () => {
    expect(formatTime(912.25, null)).toBe("912.3");
  });
});

it("labels distances by coordinate system", () => {
  expect(formatDistance(1234.56, "geographic")).toBe("1,234.6 km");
  expect(formatDistance(40, "planar")).toBe("40 units");
});

it("splits long durations into hours and minutes", () => {
  expect(formatDuration(58)).toBe("58 min");
  expect(formatDuration(119.6)).toBe("2 h 0 min");
});

it("does not show tiny runtimes as zero", () => {
  expect(formatRuntime(0.0002)).toBe("under 1 ms");
  expect(formatRuntime(0.0307)).toBe("30.7 ms");
  expect(formatRuntime(3.14)).toBe("3.1 s");
});
