import { useSyncExternalStore } from "react";

export interface CompareEntry {
  id: number;
  title: string;
  media_type: "movie" | "tv";
}

const KEY = "cinemind.compare";
export const MAX_COMPARE = 4;
const listeners = new Set<() => void>();

function read(): CompareEntry[] {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

let entries: CompareEntry[] = read();

function write(next: CompareEntry[]) {
  entries = next;
  sessionStorage.setItem(KEY, JSON.stringify(next));
  listeners.forEach((listener) => listener());
}

export const compareStore = {
  get: () => entries,
  /** Returns a message when the title cannot be added. */
  toggle(entry: CompareEntry): string | null {
    if (entries.some((e) => e.id === entry.id)) {
      write(entries.filter((e) => e.id !== entry.id));
      return null;
    }
    if (entries.length >= MAX_COMPARE) return `Compare up to ${MAX_COMPARE} titles at a time.`;
    if (entries.length && entries[0].media_type !== entry.media_type) {
      return "Compare movies with movies, or series with series.";
    }
    write([...entries, { id: entry.id, title: entry.title, media_type: entry.media_type }]);
    return null;
  },
  clear: () => write([]),
};

export function useCompare(): CompareEntry[] {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    compareStore.get,
  );
}
