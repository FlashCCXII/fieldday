// src/utils/games.js
//
// Presentation helpers for fixtures: kickoff, spread and total, the way a
// sportsbook row writes them ("Thu 8:15p · GB −3 · O/U 44.5").

const DAY = { weekday: "short" };
const DATE = { weekday: "short", month: "short", day: "numeric" };

/** Parse "2026-09-24" as a LOCAL date (new Date() would treat it as UTC midnight). */
export function localDate(iso) {
  if (!iso) return null;
  const [y, m, d] = String(iso).split("-").map(Number);
  return new Date(y, m - 1, d);
}

export function formatDay(iso, withDate = false) {
  const d = localDate(iso);
  return d ? d.toLocaleDateString(undefined, withDate ? DATE : DAY) : "TBC";
}

/**
 * "8:15p" from an Eastern wall-clock "20:15". Only used when a game has no
 * start_at instant; it's then labelled ET, since it isn't the viewer's time.
 */
export function formatKickoff(time) {
  const m = /^(\d{1,2}):(\d{2})/.exec(time || "");
  if (!m) return null;
  let h = Number(m[1]);
  const suffix = h >= 12 ? "p" : "a";
  h = h % 12 || 12;
  return `${h}:${m[2]}${suffix}`;
}

// --- Kickoff in the VIEWER's timezone -----------------------------------------
//
// The API sends `start_at` as a UTC instant ("2026-09-28T00:20:00Z") wherever
// the source has a kickoff time (backend core/clock.py). Date and time are
// shown in the browser's own zone, so SNF reads "Sun 5:20p" in California and
// "Sun 8:20p" in New York. Without start_at we fall back to the Eastern date
// and time, marked ET.

export function startDate(game) {
  if (!game?.start_at) return null;
  const d = new Date(game.start_at);
  return Number.isNaN(d.getTime()) ? null : d;
}

function clock12(d) {
  let h = d.getHours();
  const suffix = h >= 12 ? "p" : "a";
  h = h % 12 || 12;
  return `${h}:${String(d.getMinutes()).padStart(2, "0")}${suffix}`;
}

/** The viewer-local calendar date of a game ("2026-09-27"), for grouping. */
export function localDayKey(game) {
  const d = startDate(game);
  if (!d) return game?.game_date ?? null;
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** "Sun 5:20p" (local), or "Sun 8:20p ET" when only the Eastern time is known. */
export function formatStart(game, withDate = false) {
  const d = startDate(game);
  if (d) {
    return `${d.toLocaleDateString(undefined, withDate ? DATE : DAY)} ${clock12(d)}`;
  }
  const kick = formatKickoff(game?.kickoff_time);
  return [formatDay(game?.game_date, withDate), kick ? `${kick} ET` : null].filter(Boolean).join(" ");
}

// How long after kickoff a game is presumed still in progress. Past this and
// still without a score, it's "result pending" (scores arrive with the data
// refresh, not live).
// How long after the start a game can still be on. Kept close to the backend's
// results clock (core/results_due.GAME_HOURS), so a finished match reads
// "Result pending", not "Live" (soccer showed Live 3 hours after kickoff).
const LIVE_HOURS = { nfl: 4, cfb: 4.5, nba: 3, wnba: 2.5, nhl: 3, mlb: 3.5, soccer: 2.25 };

/** "final" | "live" | "pending" | "upcoming". */
export function gameStatus(game, now = new Date()) {
  if (game?.is_final) return "final";
  const d = startDate(game);
  if (!d || now < d) return "upcoming";
  const hours = LIVE_HOURS[game?.league] ?? LIVE_HOURS[game?.sport] ?? 4;
  return now - d < hours * 3600000 ? "live" : "pending";
}

/**
 * "GB −3" - the favourite and the number, sportsbook style.
 *
 * nflverse's spread_line is the HOME team's expected margin: positive means
 * the home team is favoured (it "lines up with" home score minus away score).
 */
export function formatSpread(game) {
  const s = game?.spread_line;
  if (s == null || Number.isNaN(Number(s))) return null;
  if (Number(s) === 0) return "PK";
  // CFB's FCS teams often have no abbreviation; fall back to the name.
  const fav = s > 0 ? game.home_team_abbr ?? game.home_team_name : game.away_team_abbr ?? game.away_team_name;
  return `${fav} −${Math.abs(Number(s))}`;
}

export function formatTotal(game) {
  const t = game?.total_line;
  return t == null ? null : `O/U ${Number(t)}`;
}

/** Everything after the teams, in one line. Skips what the data lacks. */
export function gameMeta(game, { withDate = false } = {}) {
  const status = gameStatus(game);
  if (status === "final") {
    return `Final · ${game.away_score}–${game.home_score}`;
  }
  const when = status === "live" ? `Live · started ${clock12(startDate(game))}`
    : status === "pending" ? "Result pending"
    : formatStart(game, withDate);
  return [when, formatSpread(game), formatTotal(game)].filter(Boolean).join(" · ");
}

/** Whole days from today to an ISO date (negative = past), or null. */
export function daysUntil(iso) {
  const d = localDate(iso);
  if (!d) return null;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((d - today) / 86400000);
}

/**
 * The schedule endpoints return the NEXT scheduled slate when nothing is in
 * the coming week (e.g. the NBA's opening night in September). This says so,
 * so a slate a month out isn't presented as "this week".
 */
export function isFarSlate(games, windowDays = 8) {
  const next = (games ?? []).find((g) => !g.is_final);
  const n = next ? daysUntil(next.game_date) : null;
  return n != null && n > windowDays;
}

/** What a league calls a round: "Week" (NFL, CFB), "Matchweek" (domestic soccer), "Matchday" (Champions League). */
export function roundWord(league, sport) {
  if (league === "ucl") return "Matchday";
  return sport === "soccer" ? "Matchweek" : "Week";
}

/**
 * The round most of these games belong to. A rescheduled fixture keeps its
 * original round - La Liga, Dec 2026: matchweek 23 and 8 games played during
 * matchweek 15 - so the first game's round could label the whole slate wrong.
 * Ties go to the earlier round. Null when the league has no rounds.
 */
export function slateRound(games) {
  const withRound = (games ?? []).filter((g) => g.week != null);
  const open = withRound.filter((g) => !g.is_final);
  const pool = open.length ? open : withRound;
  if (!pool.length) return null;
  const counts = new Map();
  for (const g of pool) counts.set(g.week, (counts.get(g.week) || 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0][0];
}

/** Label for a slate: "Week 3" (NFL), "Matchweek 15" (La Liga) or "Thu, Oct 22" (NBA). */
export function slateLabel(games, league, sport) {
  if (!games?.length) return null;
  // Football and soccer run in rounds; the NBA, NHL, MLB and WNBA don't.
  const round = league === "nba" ? null : slateRound(games);
  if (round != null) return `${roundWord(league, sport)} ${round}`;
  return formatDay(games[0].game_date, true);
}

/** A side's season record from a matchup ("3-1"), or null. backend core/records.py. */
export function recordOf(game, side) {
  return side === "home" ? game?.home_record ?? null : game?.away_record ?? null;
}
