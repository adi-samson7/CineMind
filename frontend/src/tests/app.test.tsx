import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { card, mockApi, renderApp, state, user } from "./utils";

const signedIn = { "GET /auth/me": user };
const signedOut = {
  "GET /auth/me": () => ({ status: 401, body: { error: { code: "unauthorized", message: "Please sign in." } } }),
};
const home = {
  hero: null,
  catalog_size: 2,
  profile: { maturity: 0.4, signals: 2, has_evidence: true },
  sections: [{ id: "continue", title: "Continue discovering", subtitle: "", items: [card(1, "Alpha"), card(2, "Beta", { is_exploration: true })] }],
};
const options = {
  genres: [{ value: "drama", label: "Drama" }, { value: "horror", label: "Horror" }],
  languages: [{ value: "ko", label: "Korean" }],
  countries: [{ value: "IN", label: "India" }],
  eras: [{ value: "1990s", label: "1990s" }],
  content_types: [{ value: "movie", label: "Movies" }, { value: "tv", label: "TV series" }, { value: "both", label: "Both equally" }],
  runtimes: [{ value: "short", label: "Short films" }],
  series: [{ value: "limited", label: "Limited series" }],
  style_questions: [{ id: "slow_burn", question: "Do you enjoy slow-burn storytelling?" }],
  traits: [],
};
const full = (changes = {}) => ({ ...state, note: "", review: null, viewings: [], feedback_explanations: {}, list_ids: [], ...changes });
const facets = { genres: [{ value: "drama", label: "Drama", count: 3 }], languages: [], countries: [], certifications: [], streaming_providers: [], streaming_regions: [], year_min: 1990, year_max: 2026 };

describe("authentication", () => {
  it("redirects visitors to sign in and signs them in with the CSRF header", async () => {
    let authenticated = false;
    const api = mockApi({
      "GET /auth/me": () => (authenticated ? { body: user } : { status: 401, body: {} }),
      "POST /auth/login": () => {
        authenticated = true;
        return { body: user };
      },
      "GET /recommendations/home": home,
    });
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    const u = userEvent.setup();
    await u.type(screen.getByLabelText("E-mail"), "viewer@example.com");
    await u.type(screen.getByLabelText("Password"), "secret-pass-1");
    await u.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Continue discovering" })).toBeInTheDocument();
    const [login] = api.find("POST", "/auth/login");
    expect(login.body).toEqual({ email: "viewer@example.com", password: "secret-pass-1" });
    expect(login.headers["X-Requested-With"]).toBeTruthy();
  });

  it("shows the server's error message", async () => {
    mockApi({
      ...signedOut,
      "POST /auth/login": () => ({ status: 401, body: { error: { code: "unauthorized", message: "Incorrect e-mail or password." } } }),
    });
    renderApp("/login");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("E-mail"), "a@b.co");
    await u.type(screen.getByLabelText("Password"), "wrong");
    await u.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect e-mail or password.");
  });

  it("never displays another account's data after signing out", async () => {
    let authenticated = true;
    mockApi({
      "GET /auth/me": () => (authenticated ? { body: user } : { status: 401, body: {} }),
      "GET /recommendations/home": home,
      "POST /auth/logout": () => {
        authenticated = false;
        return { status: 204 };
      },
    });
    renderApp("/");
    await screen.findByRole("heading", { name: "Continue discovering" });
    const u = userEvent.setup();
    await u.click(screen.getByRole("button", { name: "Account menu" }));
    await u.click(await screen.findByRole("menuitem", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByText("Alpha")).not.toBeInTheDocument();
  });
});

describe("navigation and discovery", () => {
  it("offers all ten destinations and moves between them", async () => {
    mockApi({
      ...signedIn,
      "GET /recommendations/home": home,
      "GET /watchlist": { tab: "want_to_watch", counts: { want_to_watch: 0 }, items: [] },
    });
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    for (const name of ["Home", "Discover", "Movies", "TV Shows", "Recommendations", "Watchlist", "History", "Taste Profile", "Analytics", "Settings"]) {
      expect(within(nav).getByRole("link", { name })).toBeInTheDocument();
    }
    await userEvent.click(within(nav).getByRole("link", { name: "Watchlist" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Watchlist" })).toBeInTheDocument();
    expect(await screen.findByText("Nothing here yet")).toBeInTheDocument();
  });

  it("has a mobile quick bar and drawer", async () => {
    mockApi({ ...signedIn, "GET /recommendations/home": home });
    renderApp("/");
    const quick = await screen.findByRole("navigation", { name: "Quick" });
    await userEvent.click(within(quick).getByRole("button", { name: "More" }));
    expect(await screen.findByRole("navigation", { name: "Mobile" })).toBeInTheDocument();
  });

  it("suggests titles while typing", async () => {
    mockApi({
      ...signedIn,
      "GET /recommendations/home": home,
      "GET /search/suggest": { titles: [{ id: 9, title: "Gamma Ray", media_type: "tv", year: 2019, poster_url: null }], people: [] },
    });
    renderApp("/");
    await userEvent.type(await screen.findByRole("combobox", { name: "Search titles and people" }), "gam");
    expect(await screen.findByRole("option", { name: /Gamma Ray/ })).toBeInTheDocument();
  });

  it("sends natural-language queries and shows what was understood", async () => {
    const api = mockApi({
      ...signedIn,
      "POST /search/discover": { interpretation: ["Korean language", "Crime"], relaxed: [], unresolved_reference: null, method: "rules", items: [card(3, "Night Ledger", { matched: ["Crime"] })] },
    });
    renderApp("/discover");
    await userEvent.type(await screen.findByLabelText("Describe what you want to watch"), "korean crime");
    await userEvent.click(screen.getByRole("button", { name: "Find" }));
    expect(await screen.findByText("Korean language")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Night Ledger" })).toHaveAttribute("href", "/movie/3");
    expect(api.find("POST", "/search/discover")[0].body).toEqual({ query: "korean crime" });
  });

  it("filters the movie catalogue through the query string", async () => {
    const api = mockApi({
      ...signedIn,
      "GET /search/facets": facets,
      "GET /search": { items: [card(1, "Alpha")], total: 1, page: 1, page_size: 24, pages: 1 },
    });
    renderApp("/movies");
    await screen.findByRole("link", { name: "Alpha" });
    const u = userEvent.setup();
    await u.click(screen.getByRole("button", { name: "Filters" }));
    await u.selectOptions(await screen.findByLabelText("Genre"), "drama");
    await waitFor(() =>
      expect(api.calls.some((c) => c.path.startsWith("/search?") && c.path.includes("genres=drama") && c.path.includes("media_type=movie"))).toBe(true),
    );
  });
});

describe("title cards", () => {
  it("shows match, explanation and exploration labels", async () => {
    mockApi({ ...signedIn, "GET /recommendations/home": home });
    renderApp("/");
    expect((await screen.findAllByText("81% match")).length).toBe(2);
    expect(screen.getByText("Explore")).toBeInTheDocument();
    expect(screen.getAllByText("You often enjoy drama titles.").length).toBeGreaterThan(0);
    // Decorative on cards (the title link names them), hence hidden: true.
    expect(screen.getAllByRole("img", { name: /No poster available/, hidden: true }).length).toBe(2);
  });

  it("toggles the watchlist and favourite from the card", async () => {
    const api = mockApi({
      ...signedIn,
      "GET /recommendations/home": home,
      "PUT /watchlist/1": full({ watchlist: true }),
      "PUT /titles/1/favorite": full({ watchlist: true, favorite: true }),
    });
    renderApp("/");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Add Alpha to watchlist" }));
    expect(await screen.findByRole("button", { name: "Remove Alpha from watchlist" })).toHaveAttribute("aria-pressed", "true");
    await u.click(screen.getByRole("button", { name: "Add Alpha to favourites" }));
    expect(await screen.findByRole("button", { name: "Remove Alpha from favourites" })).toBeInTheDocument();
    expect(api.find("PUT", "/titles/1/favorite")[0].body).toEqual({ value: true });
  });

  it("collects an optional reason for a dislike", async () => {
    const api = mockApi({
      ...signedIn,
      "GET /recommendations/home": home,
      "PUT /titles/1/feedback": { state: full({ reaction: "disliked" }), characteristics: [] },
    });
    renderApp("/");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Feedback for Alpha" }));
    await u.click(await screen.findByRole("menuitem", { name: "I disliked this" }));
    await u.type(await screen.findByLabelText("Explanation"), "too slow");
    await u.click(screen.getByRole("button", { name: "Save details" }));
    await waitFor(() => expect(api.find("PUT", "/titles/1/feedback")).toHaveLength(2));
    expect(api.find("PUT", "/titles/1/feedback")[1].body).toEqual({ type: "disliked", explanation: "too slow", focus: [] });
    expect(await screen.findByText("Will not be recommended again")).toBeInTheDocument();
  });
});

describe("preferences", () => {
  it("cycles genres and saves the edited preferences", async () => {
    const current = {
      content_type: "both", genres: {}, languages: [], countries: [], eras: [], runtime_preferences: [], series_preferences: [], style: {},
      trait_overrides: {}, taste_description: "", region: "IN", loved_titles: [], disliked_titles: [], onboarding_completed: true,
    };
    const api = mockApi({
      ...signedIn,
      "GET /preferences": current,
      "GET /preferences/options": options,
      "PUT /preferences": (body: object) => ({ body: { ...current, ...body } }),
    });
    renderApp("/settings?tab=preferences");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Drama: neutral" }));
    const horror = screen.getByRole("button", { name: "Horror: neutral" });
    await u.click(horror);
    await u.click(screen.getByRole("button", { name: "Horror: liked" }));
    await u.click(screen.getByRole("button", { name: "Korean" }));
    await u.click(screen.getByRole("button", { name: "Save preferences" }));
    await waitFor(() => expect(api.find("PUT", "/preferences")).toHaveLength(1));
    expect(api.find("PUT", "/preferences")[0].body).toMatchObject({ genres: { drama: 1, horror: -1 }, languages: ["ko"] });
  });

  it("walks through onboarding and submits the choices", async () => {
    let done = false;
    const api = mockApi({
      "GET /auth/me": () => ({ body: { ...user, onboarding_completed: done } }),
      "GET /preferences/options": options,
      "GET /search": { items: [card(5, "Loved One")], total: 1, page: 1, page_size: 18, pages: 1 },
      "POST /preferences/onboarding": () => {
        done = true;
        return { body: {} };
      },
      "GET /recommendations/home": home,
    });
    renderApp("/onboarding");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Drama: neutral" }));
    await u.click(screen.getByRole("button", { name: /Continue/ }));
    await u.click(await screen.findByRole("button", { name: /Next/ }));
    await u.click(await screen.findByRole("button", { name: "Select Loved One" }));
    await u.click(screen.getByRole("button", { name: "Finish now" }));
    expect(await screen.findByRole("heading", { name: "Continue discovering" })).toBeInTheDocument();
    expect(api.find("POST", "/preferences/onboarding")[0].body).toMatchObject({ genres: { drama: 1 }, loved_title_ids: [5] });
  });
});

describe("error handling", () => {
  it("offers a retry when a page fails to load", async () => {
    let attempts = 0;
    mockApi({
      ...signedIn,
      "GET /recommendations/home": () =>
        ++attempts <= 2 ? { status: 500, body: { error: { code: "internal_error", message: "Something went wrong on our side." } } } : { body: home },
    });
    renderApp("/");
    expect(await screen.findByRole("alert", {}, { timeout: 5000 })).toHaveTextContent("Something went wrong on our side.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Continue discovering" })).toBeInTheDocument();
  });

  it("shows a not-found page", async () => {
    mockApi({ ...signedIn });
    renderApp("/nowhere");
    expect(await screen.findByText("This page does not exist")).toBeInTheDocument();
  });
});
