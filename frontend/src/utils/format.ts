import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { SentimentLabel, TitleCard } from "@/types/api";

export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs));

export function runtime(minutes: number | null | undefined): string | null {
  if (!minutes) return null;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (!hours) return `${rest}m`;
  return rest ? `${hours}h ${rest}m` : `${hours}h`;
}

export function date(value: string | null | undefined): string {
  if (!value) return "Unknown";
  // Date-only strings are parsed as local dates to avoid off-by-one days.
  const parsed = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T00:00:00`) : new Date(value);
  return parsed.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export const count = (n: number, word: string, plural = `${word}s`) =>
  `${n.toLocaleString()} ${n === 1 ? word : plural}`;

export const percent = (value: number | null | undefined, digits = 0) =>
  value === null || value === undefined ? "–" : `${(value * 100).toFixed(digits)}%`;

/** Only ever link out to web addresses supplied by providers. */
export const safeUrl = (url: string | null | undefined): string | undefined =>
  url && /^https?:\/\//i.test(url) ? url : undefined;

export const href = (item: { id: number; media_type: string }) =>
  `/${item.media_type === "tv" ? "tv" : "movie"}/${item.id}`;

export function subtitle(item: TitleCard): string {
  const parts = [item.year ? String(item.year) : null];
  if (item.media_type === "tv") {
    parts.push(item.number_of_seasons ? count(item.number_of_seasons, "season") : "Series");
  } else {
    parts.push(runtime(item.runtime_minutes) ?? "Movie");
  }
  return parts.filter(Boolean).join(" · ");
}

export const SENTIMENT: Record<SentimentLabel, { label: string; color: string }> = {
  // Diverging blue (positive) to red (negative) with a neutral grey midpoint.
  very_positive: { label: "Very positive", color: "#2f81df" },
  positive: { label: "Positive", color: "#7ab3f2" },
  mixed: { label: "Mixed", color: "#6b6e78" },
  negative: { label: "Negative", color: "#ef9595" },
  very_negative: { label: "Very negative", color: "#d9474a" },
};

export const STATUS_LABELS: Record<string, string> = {
  watching: "Currently watching",
  watched: "Watched",
  completed: "Completed",
  on_hold: "On hold",
  dropped: "Dropped",
  rewatching: "Rewatching",
};
