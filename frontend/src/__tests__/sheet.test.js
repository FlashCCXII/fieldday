// How the sheet writes numbers and times, and which plays Home leads with.
import { describe, expect, it } from "vitest";
import { chanceText, dayWord, formMarks, homePlays, joinNames, lateLeagues, lineText, marketWord, minutesSince,
         opponentText, oursText, sheetTime } from "../utils/sheet.js";
import { COPY } from "../copy/index.js";
import { gameStatus } from "../utils/games.js";

describe("numbers", () => {
  it("lines, ours and chance", () => {
    expect([lineText("OVER", 44.5), lineText("UNDER", 1.5), lineText("OVER", null)]).toEqual(["Over 44.5", "Under 1.5", ""]);
    expect([marketWord("Rebounds"), marketWord("Anytime TD"), marketWord("3-pointers made")])
      .toEqual(["rebounds", "anytime TD", "3-pointers made"]);
    expect([oursText(59.43), oursText(0.817), oursText(2.996), oursText(null)]).toEqual(["59.4", "0.82", "3.00", ""]);
    expect(chanceText(75.6)).toBe("76%");
  });

  it("the opponent from the matchup", () => {
    expect(opponentText("SF @ NYG", "NYG", true)).toBe("vs SF");
    expect(opponentText("SF @ NYG", "SF", false)).toBe("@ NYG");
    expect(opponentText("SF @ NYG", "NYG")).toBe("vs SF");
    expect(opponentText("", "NYG", true)).toBe("");
  });
});

describe("times", () => {
  const now = new Date(2026, 11, 2, 15, 0);     // Wed 2 Dec, 3pm local
  it("today's games print the time only, later ones the day too", () => {
    expect(sheetTime({ start_at: new Date(2026, 11, 2, 19, 0).toISOString() }, now)).toBe("7:00p");
    expect(sheetTime({ start_at: new Date(2026, 11, 3, 20, 15).toISOString() }, now)).toBe("Thu 8:15p");
    expect(sheetTime({ game_date: "2026-12-06", kickoff_time: "13:00" }, now)).toBe("Sun 1:00p ET");
    expect(dayWord("2026-12-02", now)).toBeNull();
  });

  it("freshness", () => {
    expect(minutesSince(new Date(now.getTime() - 4 * 60000).toISOString(), now)).toBe(4);
    expect([COPY.sheet.updated(0), COPY.sheet.updated(4), COPY.sheet.updated(130)])
      .toEqual(["Updated just now", "Updated 4 min ago", "Updated 2 hr ago"]);
  });

  it("late results: 6 hours, NFL 12", () => {
    const at = (h) => new Date(now.getTime() - h * 3600000).toISOString();
    const status = { leagues: {
      nba: { results_waiting: 8, results_due_since: at(18) },
      nfl: { results_waiting: 2, results_due_since: at(9) },
      nhl: { results_waiting: 0, results_due_since: null },
      laliga: { results_waiting: 1, results_due_since: at(1) },
    } };
    expect(lateLeagues(status, now)).toEqual(["nba"]);
    expect(joinNames(["NBA", "NHL", "La Liga"])).toBe("NBA, NHL and La Liga");
    expect(COPY.sheet.late("NBA")).toBe("NBA results are late. Picks will settle when they land.");
  });
});

describe("homePlays", () => {
  const p = (id, day, dir, prob, book = "prizepicks") => ({ id, game_date: day, direction: dir, probability: prob, line_book: book });
  it("tonight first, posted lines before stand-ins, balanced sides", () => {
    const all = [
      p(1, "2026-12-03", "UNDER", 90), p(2, "2026-12-02", "UNDER", 80), p(3, "2026-12-02", "UNDER", 78),
      p(4, "2026-12-02", "OVER", 70), p(5, "2026-12-02", "OVER", 85, null), p(6, "2026-12-02", "UNDER", 75),
    ];
    expect(homePlays(all, 4).map((x) => x.id)).toEqual([2, 3, 4, 5]);   // 5 is the strongest but has no posted line
  });
});

describe("form marks", () => {
  it("oldest first, push on the line", () => {
    expect(formMarks([10, 2, 5, 7], 5, 10)).toEqual(["over", "push", "under", "over"]);
  });
});

describe("live or finished", () => {
  it("a soccer match isn't live 3 hours after kickoff", () => {
    const now = new Date("2026-12-02T21:00:00Z");
    const game = { league: "laliga", sport: "soccer", start_at: "2026-12-02T18:00:00Z" };
    expect(gameStatus(game, now)).toBe("pending");
    expect(gameStatus({ ...game, start_at: "2026-12-02T19:30:00Z" }, now)).toBe("live");
    expect(gameStatus({ league: "nfl", start_at: "2026-12-02T18:00:00Z" }, now)).toBe("live");
  });
});
