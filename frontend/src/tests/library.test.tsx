import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { safeUrl } from "@/utils/format";
import { card, mockApi, renderApp, state, user } from "./utils";

const counts = { want_to_watch: 1, watching: 1, watched: 0, completed: 0, on_hold: 0, dropped: 0, rewatch: 0, favorites: 0 };

describe("watchlist", () => {
  it("switches between status tabs with their counts", async () => {
    const api = mockApi({
      "GET /auth/me": user,
      "GET /watchlist": (_body: unknown, url: URL) => ({
        body: {
          tab: url.searchParams.get("tab"),
          counts,
          items: url.searchParams.get("tab") === "watching"
            ? [card(2, "Second Show", { media_type: "tv", state: { ...state, status: "watching" } })]
            : [card(1, "Saved Film", { state: { ...state, watchlist: true } })],
        },
      }),
    });
    renderApp("/watchlist");
    expect(await screen.findByRole("link", { name: "Saved Film" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /Watching/ }));
    expect(await screen.findByRole("link", { name: "Second Show" })).toHaveAttribute("href", "/tv/2");
    expect(api.calls.some((c) => c.path.includes("tab=watching"))).toBe(true);
  });

  it("creates a custom list and opens it", async () => {
    const created = { id: 4, name: "Weekend", description: "", count: 0, posters: [], updated_at: "2026-01-01", items: [] };
    const api = mockApi({
      "GET /auth/me": user,
      "GET /watchlist": { tab: "want_to_watch", counts, items: [] },
      "GET /lists": { lists: [] },
      "POST /lists": () => ({ status: 201, body: created }),
      "GET /lists/4": created,
    });
    renderApp("/watchlist?tab=lists");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "New list" }));
    await u.type(await screen.findByLabelText("Name"), "Weekend");
    await u.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("heading", { name: "Weekend" })).toBeInTheDocument();
    await waitFor(() => expect(api.find("POST", "/lists")[0].body).toEqual({ name: "Weekend", description: "" }));
  });
});

describe("external links", () => {
  it("only allows web addresses", () => {
    expect(safeUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeUrl("javascript:alert(1)")).toBeUndefined();
    expect(safeUrl("data:text/html,x")).toBeUndefined();
    expect(safeUrl(null)).toBeUndefined();
  });
});
