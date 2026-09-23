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
 * "8:15p" from nflverse's "20:15". The schedule publishes kickoff in US
 * Eastern and so does this - it's labelled ET where space allows rather than
 * converted, because the API gives no timezone to convert FROM with certainty.
 */
export function formatKickoff(time) {
  const m = /^(\d{1,2}):(\d{2})/.exec(time || "");
  if (!m) return null;
  let h = Number(m[1]);
  const suffix = h >= 12 ? "p" : "a";
  h = h % 12 || 12;
  return `${h}:${m[2]}${suffix}`;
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
  if (game?.is_final) {
    return `Final · ${game.away_score}–${game.home_score}`;
  }
  const kick = formatKickoff(game?.kickoff_time);
  const when = [formatDay(game?.game_date, withDate), kick].filter(Boolean).join(" ");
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

/** Label for a slate: "Week 3" (NFL) or "Thu, Oct 22" (NBA). */
export function slateLabel(games, league) {
  if (!games?.length) return null;
  // Football (NFL, CFB) runs in weeks; the NBA doesn't.
  if (league !== "nba" && games[0].week != null) return `Week ${games[0].week}`;
  return formatDay(games[0].game_date, true);
}
