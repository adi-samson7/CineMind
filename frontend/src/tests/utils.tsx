/** Test helpers: a fake API (test data only) and a router-aware renderer. */
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import App from "@/app/App";
import { createQueryClient, Providers } from "@/app/providers";
import type { TitleCard, TitleState, User } from "@/types/api";

export const user: User = {
  id: 1,
  email: "viewer@example.com",
  display_name: "Viewer",
  is_admin: false,
  is_guest: false,
  bio: "",
  region: "IN",
  avatar_url: null,
  onboarding_completed: true,
  created_at: "2026-01-01T00:00:00Z",
};

export const state: TitleState = {
  rating: null,
  reaction: null,
  interest: null,
  steer: null,
  favorite: false,
  watchlist: false,
  status: null,
  watch_count: 0,
};

export function card(id: number, title: string, extra: Partial<TitleCard> = {}): TitleCard {
  return {
    id,
    media_type: "movie",
    title,
    original_title: null,
    year: 2020,
    release_date: "2020-01-01",
    poster_url: null,
    backdrop_url: null,
    vote_average: 7.4,
    vote_count: 100,
    rating_source: "tmdb",
    genres: ["Drama"],
    original_language: "en",
    language_name: "English",
    runtime_minutes: 100,
    number_of_seasons: null,
    number_of_episodes: null,
    status: null,
    certification: null,
    overview: "A test overview.",
    match: 81,
    explanations: [{ kind: "genre", text: "You often enjoy drama titles.", weight: 1, evidence: {} }],
    is_exploration: false,
    state: { ...state },
    ...extra,
  };
}

type Handler = (body: any, url: URL) => { status?: number; body?: unknown };

export function mockApi(routes: Record<string, Handler | unknown>) {
  const calls: { method: string; path: string; body: any; headers: Record<string, string> }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://localhost");
    const method = init.method ?? "GET";
    const path = url.pathname.replace(/^\/api/, "");
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    calls.push({ method, path: path + url.search, body, headers: init.headers as Record<string, string> });
    const route = routes[`${method} ${path}`];
    if (route === undefined) {
      return new Response(JSON.stringify({ error: { code: "not_found", message: `No mock for ${method} ${path}` } }), { status: 404 });
    }
    const result = typeof route === "function" ? (route as Handler)(body, url) : { body: route };
    if (result.status === 204) return new Response(null, { status: 204 });
    return new Response(JSON.stringify(result.body ?? {}), {
      status: result.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return {
    calls,
    find: (method: string, path: string) => calls.filter((c) => c.method === method && c.path.split("?")[0] === path),
  };
}

export function renderApp(path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Providers client={createQueryClient()}>
        <App />
      </Providers>
    </MemoryRouter>,
  );
}
