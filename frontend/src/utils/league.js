// src/utils/league.js
//
// Which league the app opens on.
//
// It used to be a hardcoded `useState("nba")`, so every visit from September to
// late October opened on a league with no games - and, until the matching
// backend fix, on the last day of a season that hadn't started. The rule now:
//
//   1. The user's last explicit choice, if they've made one.
//   2. Otherwise whichever league is in season today.
//
// "In season" is a calendar rule rather than a request to the server, because
// it decides the very first render; waiting on a network call to know which
// league to fetch would add a round trip to every cold load (and a cold load on
// the free tier is already ~30s). The boundaries only need to be roughly right -
// the user can switch, and the choice sticks.

const STORAGE_KEY = "fieldday.league";
// Any plausible league id is remembered; whether the server still serves it
// is checked once GET /leagues answers (App.jsx), not by a list kept here.
// Ids like "bundesliga" and "ligue1" too - the old /^[a-z]{2,5}$/ forgot them.
const LEAGUE_ID = /^[a-z0-9]{2,12}$/;

/**
 * The league in season on `date`.
 *
 * NFL regular season + playoffs: early September to mid February.
 * NBA regular season + playoffs: late October to mid June.
 *
 * Where they overlap (late October to mid February) the NFL wins. It's the
 * richer product here - composites, injuries, game environment - and its
 * weekly rhythm is what the refresh job and bet settlement are built around.
 * From mid February to mid June only the NBA is playing. From mid June to
 * September neither is, and the NFL is next.
 */
export function inSeasonLeague(date = new Date()) {
  const m = date.getMonth() + 1; // 1-12
  const d = date.getDate();
  const afterFeb15 = m > 2 || (m === 2 && d > 15);
  const beforeJun20 = m < 6 || (m === 6 && d <= 20);
  return afterFeb15 && beforeJun20 ? "nba" : "nfl";
}

export function initialLeague() {
  // Storage can be unavailable (private mode, blocked cookies) and must never
  // stop the app from rendering.
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved && LEAGUE_ID.test(saved)) return saved;
  } catch {
    /* fall through to the calendar */
  }
  return inSeasonLeague();
}

export function rememberLeague(league) {
  if (!LEAGUE_ID.test(league || "")) return;
  try {
    window.localStorage.setItem(STORAGE_KEY, league);
  } catch {
    /* not remembering is fine */
  }
}

/** "March" from a season start date "2027-03-20" (league payload `season_starts`), or null. */
export function seasonMonth(iso) {
  const [y, m] = String(iso ?? "").split("-").map(Number);
  if (!y || !m) return null;
  return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "long" });
}
