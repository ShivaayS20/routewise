import type { Scenario } from "../types";

const MINUTES_PER_DAY = 24 * 60;

/** Shows a clock time when the scenario has one, otherwise elapsed scenario time. */
export function formatTime(minutes: number, startsAt: Scenario["starts_at"]): string {
  if (!startsAt) return formatNumber(minutes);
  const [startHour = 0, startMinute = 0] = startsAt.split(":").map(Number);
  const total = Math.round(startHour * 60 + startMinute + minutes) % MINUTES_PER_DAY;
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(Math.floor(total / 60))}:${pad(total % 60)}`;
}

export function formatNumber(value: number): string {
  return value.toLocaleString("en", { maximumFractionDigits: 1 });
}

export function formatPercent(share: number): string {
  return share.toLocaleString("en", { style: "percent", maximumFractionDigits: 1 });
}

/** Shows an ISO date such as 2026-12-14 as 14 December 2026, whatever the local time zone. */
export function formatDate(day: string): string {
  return new Date(day).toLocaleDateString("en-GB", { dateStyle: "long", timeZone: "UTC" });
}

export function formatDistance(
  distance: number,
  coordinateSystem: Scenario["coordinate_system"],
): string {
  return `${formatNumber(distance)} ${coordinateSystem === "geographic" ? "km" : "units"}`;
}

export function formatDuration(minutes: number): string {
  const total = Math.round(minutes);
  const hours = Math.floor(total / 60);
  return hours > 0 ? `${hours} h ${total % 60} min` : `${total} min`;
}

export function formatRuntime(seconds: number): string {
  if (seconds >= 1) return `${formatNumber(seconds)} s`;
  const milliseconds = seconds * 1000;
  return milliseconds < 1 ? "under 1 ms" : `${formatNumber(milliseconds)} ms`;
}
