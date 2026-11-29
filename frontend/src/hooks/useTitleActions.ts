import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/common/Toast";
import { api } from "@/services/api";
import type { Characteristic, FullTitleState } from "@/types/api";

/** Replace the viewer state of one title inside any cached response. */
export function patchState(data: unknown, id: number, state: FullTitleState): unknown {
  if (Array.isArray(data)) {
    let changed = false;
    const next = data.map((entry) => {
      const result = patchState(entry, id, state);
      changed ||= result !== entry;
      return result;
    });
    return changed ? next : data;
  }
  if (!data || typeof data !== "object") return data;
  const record = data as Record<string, unknown>;
  if (record.id === id && record.state && typeof record.state === "object") {
    return { ...record, state: { ...(record.state as object), ...state } };
  }
  let copy: Record<string, unknown> | null = null;
  for (const [key, value] of Object.entries(record)) {
    const result = patchState(value, id, state);
    if (result !== value) (copy ??= { ...record })[key] = result;
  }
  return copy ?? data;
}

// Views that list titles by interaction must reload; recommendation views are only
// marked stale so cards do not jump around while the user is clicking them.
const RELOAD_NOW = new Set(["watchlist", "history", "title-match", "taste", "analytics", "lists"]);
const RELOAD_LATER = new Set(["home", "recommendations", "search", "discover", "compare", "title"]);

export function applyState(client: QueryClient, id: number, state: FullTitleState) {
  client.setQueriesData({ predicate: () => true }, (data) => patchState(data, id, state));
  client.invalidateQueries({ predicate: (q) => RELOAD_NOW.has(String(q.queryKey[0])) });
  client.invalidateQueries({
    predicate: (q) => RELOAD_LATER.has(String(q.queryKey[0])),
    refetchType: "none",
  });
}

export interface Feedback {
  type: string;
  explanation?: string;
  focus?: string[];
  source?: string;
}

export function useTitleActions(id: number) {
  const client = useQueryClient();
  const toast = useToast();

  function useAction<V>(run: (value: V) => Promise<FullTitleState>, message?: (v: V) => string) {
    return useMutation({
      mutationFn: run,
      onSuccess: (state, value) => {
        applyState(client, id, state);
        if (message) toast.success(message(value));
      },
      onError: (error: Error) => toast.error(error.message),
    });
  }

  const feedback = useMutation({
    mutationFn: (body: Feedback) =>
      api.put<{ state: FullTitleState; characteristics: Characteristic[] }>(
        `/titles/${id}/feedback`,
        body,
      ),
    onSuccess: (result) => {
      applyState(client, id, result.state);
      toast.success("Noted. Your recommendations will reflect this.");
    },
    onError: (error: Error) => toast.error(error.message),
  });

  return {
    feedback,
    clearFeedback: useAction((category: string) =>
      api.delete<FullTitleState>(`/titles/${id}/feedback/${category}`),
    ),
    rate: useAction(
      (rating: number | null) =>
        rating === null
          ? api.delete<FullTitleState>(`/ratings/${id}`)
          : api.put<FullTitleState>(`/ratings/${id}`, { rating }),
      (r) => (r === null ? "Rating removed" : `Rated ${r} of 5`),
    ),
    favorite: useAction(
      (value: boolean) => api.put<FullTitleState>(`/titles/${id}/favorite`, { value }),
      (v) => (v ? "Added to favourites" : "Removed from favourites"),
    ),
    watchlist: useAction(
      (value: boolean) =>
        value
          ? api.put<FullTitleState>(`/watchlist/${id}`)
          : api.delete<FullTitleState>(`/watchlist/${id}`),
      (v) => (v ? "Added to your watchlist" : "Removed from your watchlist"),
    ),
    status: useAction(
      (body: { status: string | null; watched_on?: string }) =>
        api.put<FullTitleState>(`/titles/${id}/status`, body),
      () => "Status updated",
    ),
    logViewing: useAction(
      (watched_on: string) => api.post<FullTitleState>("/history", { title_id: id, watched_on }),
      () => "Viewing logged",
    ),
    note: useAction(
      (body: string) => api.put<FullTitleState>(`/titles/${id}/note`, { body }),
      () => "Note saved",
    ),
  };
}
