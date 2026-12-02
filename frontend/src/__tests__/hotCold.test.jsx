// @vitest-environment jsdom
//
// Item 26: Hot & Cold uses the shared filter bar (state in the URL), shows a
// few cards per section with "See all", and Last 5 / Last 10 changes who's in.
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";

import { useUrlFilters } from "../hooks/useUrlFilters.js";

const T = (i, over, league = "nba", market = "PTS") => ({
  league, player_id: i, player_name: `Player ${i}`, team_abbr: "AAA", matchup: "AAA @ BBB", market, line: 20,
  values: over, games: over.length, overs: over.filter((v) => v > 20).length, unders: over.filter((v) => v < 20).length,
  projection: 22, p_side: 61, streak: { length: 2 }, context: { clean: null },
});
const HOT10 = Array(10).fill(30);
const COLD10 = Array(10).fill(10);
const HOT5_ONLY = [30, 30, 30, 30, 30, 10, 10, 10, 10, 10];
const ITEMS = [
  ...[1, 2, 3, 4, 5, 6].map((i) => T(i, HOT10)),
  T(7, COLD10), T(8, HOT5_ONLY), T(9, HOT10, "nhl", "SHOTS_ON_GOAL"),
];
vi.mock("../hooks/useHub.js", () => ({ useTrends: () => ({ data: { items: ITEMS, leagues: ["nba", "nhl"] }, isLoading: false }) }));
vi.mock("../hooks/useLeagues.js", () => ({
  useLeagues: () => ({ leagues: [{ id: "nba", short_name: "NBA" }, { id: "nhl", short_name: "NHL" }] }),
}));
vi.mock("../utils/league.js", () => ({ initialLeague: () => "nba" }));

let loc;
function Spy() { loc = useLocation(); return null; }
async function renderBoard(url = "/discover") {
  const { default: HotCold } = await import("../components/discover/HotCold.jsx");
  return render(<MemoryRouter initialEntries={[url]}><HotCold /><Spy /></MemoryRouter>);
}

beforeEach(() => window.localStorage.clear());
afterEach(cleanup);

describe("Hot & Cold (26a)", () => {
  it("defaults to the last-used sport and shows up to 6 per section", async () => {
    await renderBoard();
    expect(screen.getByRole("radio", { name: /NBA/ }).getAttribute("aria-checked")).toBe("true");
    // Form lines now (DESIGN.md): the record is the marks' label, six per section, then See all.
    expect(screen.getByRole("heading", { name: "Hot" })).toBeTruthy();
    expect(screen.getByText("6 hot")).toBeTruthy();
    expect(screen.getAllByRole("img", { name: /Over in 10 of the last 10/ }).length).toBe(6);
    expect(screen.queryByRole("button", { name: /See all/ })).toBeNull();     // all six fit
    expect(screen.getByRole("heading", { name: "Cold" })).toBeTruthy();
    expect(screen.queryByText("Player 9")).toBeNull();                 // NHL filtered out
  });

  it("Last 5 brings in a player who is hot only lately, and the URL keeps it", async () => {
    await renderBoard();
    expect(screen.queryByText("Player 8")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Last 5" }));
    fireEvent.click(screen.getByRole("button", { name: "See all (7)" }));
    expect(screen.getAllByText("Player 8").length).toBeGreaterThan(0);
    expect(loc.search).toContain("window=5");
  });

  it("Hot only hides the cold section; cards link to the player on that stat", async () => {
    await renderBoard("/discover?side=hot");
    expect(screen.queryByRole("heading", { name: /Cold/ })).toBeNull();
    const link = screen.getAllByRole("link")[0];
    expect(link.getAttribute("href")).toMatch(/\/players\/nba\/\d+\?market=PTS/);
  });
});

describe("useUrlFilters (26d)", () => {
  const DEF = { sport: "all", stat: "", picks: 3, sports: [] };
  const wrap = (url) => ({ children }) => <MemoryRouter initialEntries={[url]}>{children}<Spy /></MemoryRouter>;

  it("reads the URL, writes changes, and leaves defaults out", () => {
    const { result } = renderHook(() => useUrlFilters(DEF), { wrapper: wrap("/x?sport=nhl&sports=nba,nhl&picks=5") });
    expect(result.current[0]).toEqual({ sport: "nhl", stat: "", picks: 5, sports: ["nba", "nhl"] });
    act(() => result.current[1]({ sport: "all", stat: "PTS" }));
    expect(loc.search).toBe("?sports=nba%2Cnhl&picks=5&stat=PTS");
  });

  it("remembers the last choice when the URL is silent", () => {
    const first = renderHook(() => useUrlFilters(DEF, { remember: "k" }), { wrapper: wrap("/x") });
    act(() => first.result.current[1]({ stat: "AST" }));
    first.unmount();
    const again = renderHook(() => useUrlFilters(DEF, { remember: "k" }), { wrapper: wrap("/x") });
    expect(again.result.current[0].stat).toBe("AST");
  });
});
