// @vitest-environment jsdom
//
// Playbook (24g): no style selector or presets, the 60/70/80 chance chips,
// plain result copy (no all-hit headline), and New slip sends the recent
// picks so the backend can vary the slip.
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const post = vi.fn();
vi.mock("../services/api.js", () => ({ api: { post: (...a) => post(...a), get: vi.fn() } }));
vi.mock("../contexts/AuthContext.jsx", () => ({ useAuth: () => ({ token: "t", isAuthenticated: true }) }));
vi.mock("../contexts/BetSlipContext.jsx", () => ({ useBetSlip: () => ({ add: vi.fn() }) }));
vi.mock("../hooks/useLeagues.js", () => ({ useLeagues: () => ({ leagues: [{ id: "nhl", short_name: "NHL", markets: ["player"] }] }) }));
const PICK = (i) => ({ league: "nhl", game_id: i, game_date: "2026-11-02", matchup: `A${i} @ B${i}`, player_id: i,
  player_name: `Player ${i}`, team_abbr: `A${i}`, prop: "SHOTS_ON_GOAL", line: 2.5, direction: "UNDER",
  probability: 74, projected: 1.8, recent_avg: 2.2, line_book: "prizepicks", key: `nhl:${i}:${i}:SHOTS_ON_GOAL` });
vi.mock("../hooks/useHub.js", () => ({ useAllTopPicks: () => ({ data: { picks: [1, 2, 3, 4].map(PICK), leagues: ["nhl"] } }) }));

const RESULT = (ids) => ({ legs: ids.map(PICK), wanted: ids.length, summary: `${ids.length} picks from ${ids.length} different NHL games.`,
  avg_chance: 74, expected_hits: 2.2, all_hit: 40.5, same_game: false, seed: 42, pool: 4, too_few: null, notes: [],
  min_chance: 70, min_games: 5, skipped_new: 0, remaining_today: 2 });

function renderPage(Page) {
  return render(
    <QueryClientProvider client={new QueryClient()}><MemoryRouter><Page /></MemoryRouter></QueryClientProvider>,
  );
}

beforeEach(() => { window.localStorage.clear(); post.mockReset(); });
afterEach(cleanup);

describe("Playbook (24g)", () => {
  it("has chance chips and no styles or presets", async () => {
    const { default: Page } = await import("../pages/PlaybookPage.jsx");
    renderPage(Page);
    expect(screen.getByText("Only picks with at least this chance")).toBeTruthy();
    expect(screen.getByRole("radio", { name: "70%" }).getAttribute("aria-checked")).toBe("true");
    for (const gone of [/safer/i, /balanced/i, /bigger swing/i, /safest 3/i, /today's nba only/i]) {
      expect(screen.queryByText(gone)).toBeNull();
    }
    expect(screen.getByRole("button", { name: /games: all 4/i })).toBeTruthy();
  });

  it("shows plain results and sends recent picks on New slip", async () => {
    const { default: Page } = await import("../pages/PlaybookPage.jsx");
    post.mockResolvedValueOnce(RESULT([1, 2, 3])).mockResolvedValueOnce(RESULT([4, 2, 1]));
    renderPage(Page);
    fireEvent.click(screen.getByRole("radio", { name: "80%" }));
    fireEvent.click(screen.getByRole("button", { name: /build a slip/i }));
    await screen.findByText("3 picks from 3 different NHL games.");
    expect(screen.getByText(/Average chance per pick: 74%/)).toBeTruthy();
    expect(screen.getByText(/We expect about 2 of 3 to hit/)).toBeTruthy();
    expect(screen.queryByText(/all 3 hit/i)).toBeNull();              // only under Details
    expect(post.mock.calls[0][1].min_chance).toBe(80);
    expect(screen.getAllByText("Averaging").length).toBe(3);         // stat strip per pick
    fireEvent.click(screen.getByRole("button", { name: /new slip/i }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(post.mock.calls[1][1].recent_keys).toEqual(RESULT([1, 2, 3]).legs.map((l) => l.key));
    expect(JSON.parse(window.localStorage.getItem("fieldday-playbook")).min_chance).toBe(80);   // remembered
  });
});
