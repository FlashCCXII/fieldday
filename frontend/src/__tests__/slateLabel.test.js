import { describe, expect, it } from "vitest";
import { roundWord, slateLabel, slateRound } from "../utils/games.js";

const g = (week, extra = {}) => ({ week, game_date: "2026-12-05", is_final: false, ...extra });

describe("slateLabel", () => {
  it("La Liga, Dec 2026: rescheduled matchweek 23 and 8 games don't label matchweek 15", () => {
    const games = [g(23), g(15), g(15), g(15), g(8), g(15)];
    expect(slateRound(games)).toBe(15);
    expect(slateLabel(games, "laliga", "soccer")).toBe("Matchweek 15");
  });
  it("the Champions League says Matchday, football says Week", () => {
    expect(slateLabel([g(6)], "ucl", "soccer")).toBe("Matchday 6");
    expect(slateLabel([g(13)], "nfl", "football")).toBe("Week 13");
    expect(roundWord("cfb", "football")).toBe("Week");
  });
  it("a round split evenly across two goes to the earlier one", () => {
    expect(slateRound([g(14), g(13), g(14), g(13)])).toBe(13);
  });
  it("finished games don't decide the round of an open slate", () => {
    expect(slateRound([g(12, { is_final: true }), g(12, { is_final: true }), g(13)])).toBe(13);
  });
  it("leagues without rounds show the date", () => {
    expect(slateLabel([g(null)], "nhl", "hockey")).toMatch(/Dec/);
    expect(slateLabel([g(5)], "nba", "basketball")).toMatch(/Dec/);
  });
  it("nothing scheduled, no label", () => {
    expect(slateLabel([], "epl", "soccer")).toBe(null);
  });
});

describe("offseason", () => {
  it("names the month the season comes back", async () => {
    const { seasonMonth } = await import("../utils/league.js");
    expect(seasonMonth("2027-03-20")).toBe("March");
    expect(seasonMonth(null)).toBe(null);
  });
  it("says when it's back and that the last results follow", async () => {
    const { COPY } = await import("../copy/index.js");
    expect(COPY.games.backIn("March", true)).toBe("Back in March. The last results are below.");
    expect(COPY.games.backIn(null, true)).toBe("The last results are below.");
    expect(COPY.games.backIn("May", false)).toBe("Back in May.");
  });
});
