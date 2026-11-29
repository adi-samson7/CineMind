import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { RatingStars } from "@/components/recommendations/RatingStars";
import { patchState } from "@/hooks/useTitleActions";
import { compareStore } from "@/store/compare";
import { card, mockApi, renderApp, state, user } from "./utils";

const full = (changes = {}) => ({ ...state, note: "", review: null, viewings: [], feedback_explanations: {}, list_ids: [], ...changes });

function detail(media: "movie" | "tv", extra = {}) {
  const { match: _m, explanations: _e, state: _s, ...base } = card(7, media === "movie" ? "Paper Memory" : "Nine Lanterns", { media_type: media });
  return {
    ...base,
    tagline: null, countries: [{ code: "US", name: "United States" }], imdb_rating: null, imdb_votes: null, homepage: null,
    directors: [{ id: 3, name: "Kai Aster", profile_url: null }], writers: [], creators: [{ id: 4, name: "Jonas Reiter", profile_url: null }],
    crew: [], cast: [{ id: 5, name: "Lena Cross", profile_url: null, character: "Lead" }], companies: [], networks: [], keywords: ["memory loss"],
    videos: [{ site: "YouTube", key: "abc123", name: "Official Trailer", type: "Trailer", official: true }],
    external_ids: {}, primary_provider: "tmdb", details_fetched_at: null, movie: null, tv: null, seasons: [], state: full(), attribution: [], warning: null,
    ...extra,
  };
}

function routes(extra: Record<string, unknown>) {
  return mockApi({
    "GET /auth/me": user,
    "GET /titles/7/match": {
      match: 88, explanations: [{ kind: "genre", text: "You often enjoy thriller titles.", weight: 1, evidence: {} }],
      components: { content: 0.8 }, weights: { content: 1 }, traits: [{ id: "twist", label: "Unpredictable twists", score: 0.8, evidence: ["theme: twist"], affinity: 0.4 }],
      characteristics: [], note: "An internal estimate, not a probability.",
    },
    "GET /titles/7/streaming": { country: "IN", available_countries: [], status: "not_configured", items: [] },
    "GET /titles/7/sentiment": {
      status: "ok", analyzed_reviews: 4, excluded_reviews: 0, uncertain_reviews: 0, overall_label: "positive", mean_score: 0.4,
      positive_pct: 75, mixed_pct: 0, negative_pct: 25, distribution: { very_negative: 0, negative: 1, mixed: 0, positive: 2, very_positive: 1 },
      aspects: [{ aspect: "pacing", label_name: "Pacing", label: "negative", score: -0.5, review_count: 2, positive_pct: 0, negative_pct: 100, best_snippet: null, worst_snippet: "the pacing drags" }],
      most_praised: ["Acting"], most_criticized: ["Pacing"], praise_themes: [], complaint_themes: [], discussion_themes: [], emotional_tone: [], expectations: [],
      sources: { tmdb: 4 }, small_sample: true, model: { name: "test-model", backend: "stub", metrics: {} },
    },
    "GET /titles/7/reviews": { items: [{ id: "external-1", source: "tmdb", author: "Critic", content: "Secret ending revealed.", is_own: false, is_public: true, contains_spoilers: true, url: null, rating: null, published_at: null, sentiment: null }] },
    "GET /titles/7/similar": { items: [], story_matches: [], provider_related: [] },
    ...extra,
  });
}

describe("movie details", () => {
  it("shows metadata, match reasons and sentiment", async () => {
    routes({ "GET /movies/7": detail("movie") });
    renderApp("/movie/7");
    expect(await screen.findByRole("heading", { level: 1, name: "Paper Memory" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Kai Aster" })).toHaveAttribute("href", "/person/3");
    expect(await screen.findByText("You often enjoy thriller titles.")).toBeInTheDocument();
    expect(screen.getByText("88%")).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "Positive 75%, Mixed 0%, Negative 25%" })).toBeInTheDocument();
    expect(screen.getByText(/Very few reviews/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Pacing" }));
    expect(screen.getByText(/the pacing drags/)).toBeInTheDocument();
    expect(await screen.findByText(/needs TMDB credentials/)).toBeInTheDocument();
  });

  it("hides spoilers and loads the video player only on request", async () => {
    routes({ "GET /movies/7": detail("movie") });
    renderApp("/movie/7");
    expect(await screen.findByRole("button", { name: "Show spoilers" })).toBeInTheDocument();
    expect(screen.queryByText("Secret ending revealed.")).not.toBeInTheDocument();
    expect(document.querySelector("iframe")).toBeNull();
    const u = userEvent.setup();
    await u.click(screen.getByRole("button", { name: "Show spoilers" }));
    expect(screen.getByText("Secret ending revealed.")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Play Official Trailer on YouTube" }));
    expect(document.querySelector("iframe")?.src).toContain("youtube-nocookie.com/embed/abc123");
  });

  it("rates, sets status and saves a note", async () => {
    const api = routes({
      "GET /movies/7": detail("movie"),
      "PUT /ratings/7": (body: { rating: number }) => ({ body: full({ rating: body.rating }) }),
      "PUT /titles/7/status": (body: { status: string }) => ({ body: full({ rating: 4, status: body.status }) }),
      "PUT /titles/7/note": (body: { body: string }) => ({ body: full({ rating: 4, note: body.body }) }),
    });
    renderApp("/movie/7");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Rate 4 of 5" }));
    expect(await screen.findByRole("group", { name: "Your rating: 4 of 5" })).toBeInTheDocument();
    await u.selectOptions(screen.getByLabelText("Viewing status"), "watched");
    await waitFor(() => expect(api.find("PUT", "/titles/7/status")[0]?.body).toEqual({ status: "watched" }));
    await u.click(screen.getByText(/Personal notes/));
    await u.type(screen.getByLabelText("Personal notes"), "rewatch soon");
    await u.click(screen.getByRole("button", { name: "Save note" }));
    await waitFor(() => expect(api.find("PUT", "/titles/7/note")[0].body).toEqual({ body: "rewatch soon" }));
  });
});

describe("TV details", () => {
  const progress = { watched_episode_ids: [], watched_episodes: 0, watched_aired_episodes: 0, aired_episodes: 2, total_episodes: 2, percent: 0, seasons_watched: {}, all_seasons_loaded: true, last_watched: null, next_episode: null };

  it("expands a season and marks an episode watched", async () => {
    const show = detail("tv", {
      seasons: [{ season_number: 1, name: "Season 1", overview: "", air_date: "2017-01-01", episode_count: 2, poster_url: null }],
      tv: { first_air_date: "2017-01-01", last_air_date: null, next_episode_date: null, episode_runtime: 50, in_production: false, series_type: "Scripted" },
      progress,
    });
    const api = routes({
      "GET /tv/7": show,
      "GET /tv/7/seasons/1": { season_number: 1, name: "Season 1", episodes: [
        { id: 11, episode_number: 1, name: "Pilot", overview: "", air_date: "2017-01-01", runtime_minutes: 50, still_url: null, vote_average: null, watched: false },
      ] },
      "PUT /tv/7/episodes": { progress: { ...progress, watched_episodes: 1, percent: 50 }, state: full({ status: "watching" }) },
    });
    renderApp("/tv/7");
    expect(await screen.findByRole("heading", { level: 1, name: "Nine Lanterns" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Jonas Reiter" })).toBeInTheDocument();
    const u = userEvent.setup();
    await u.click(screen.getByRole("button", { name: /^Season 1/ }));
    await u.click(await screen.findByRole("checkbox", { name: "Episode 1 Pilot: watched" }));
    await waitFor(() => expect(api.find("PUT", "/tv/7/episodes")[0].body).toEqual({ episode_ids: [11], watched: true }));
  });
});

describe("rating control", () => {
  function Harness({ onChange }: { onChange: (v: number | null) => void }) {
    const [value, setValue] = useState<number | null>(null);
    return <RatingStars value={value} onChange={(v) => { setValue(v); onChange(v); }} />;
  }

  it("works from the keyboard in half steps and clears", async () => {
    const changes = vi.fn();
    render(<Harness onChange={changes} />);
    const u = userEvent.setup();
    await u.tab();
    await u.keyboard("{ArrowRight}{ArrowRight}{ArrowRight}{ArrowLeft}");
    expect(changes.mock.calls.map((c) => c[0])).toEqual([0.5, 1, 1.5, 1]);
    await u.keyboard("{Delete}");
    expect(changes).toHaveBeenLastCalledWith(null);
  });

  it("clears when the current value is chosen again", async () => {
    const changes = vi.fn();
    render(<Harness onChange={changes} />);
    const star = screen.getByRole("button", { name: "Rate 3 of 5" });
    star.focus();
    await userEvent.keyboard("{Enter}{Enter}");
    expect(changes.mock.calls.map((c) => c[0])).toEqual([3, null]);
  });
});

describe("state helpers", () => {
  it("updates one title everywhere in cached data without touching others", () => {
    const data = { sections: [{ items: [card(1, "A"), card(2, "B")] }], other: { id: 1 } };
    const next = patchState(data, 1, full({ watchlist: true })) as typeof data;
    expect(next.sections[0].items[0].state.watchlist).toBe(true);
    expect(next.sections[0].items[1]).toBe(data.sections[0].items[1]);
    expect(patchState(data, 99, full())).toBe(data);
  });

  it("limits comparison to four titles of one type", () => {
    compareStore.clear();
    for (const id of [1, 2, 3, 4]) expect(compareStore.toggle({ id, title: `T${id}`, media_type: "movie" })).toBeNull();
    expect(compareStore.toggle({ id: 5, title: "T5", media_type: "movie" })).toMatch(/up to 4/);
    compareStore.clear();
    compareStore.toggle({ id: 1, title: "T1", media_type: "movie" });
    expect(compareStore.toggle({ id: 2, title: "S", media_type: "tv" })).toMatch(/movies with movies/);
  });
});
