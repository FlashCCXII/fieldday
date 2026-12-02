// src/utils/sheet.js - how the sheet writes things (DESIGN.md, "Type").
//
//   lines     Over 44.5, Under 1.5, written out (Daniel, 2 Dec)
//   expected  one decimal, two under 3 (59.4, 0.82)
//   chance    76%
//   times     7:00p today, Thu 7:00p later, in the viewer's zone
import { localDate, startDate } from "./games.js";

export function lineText(direction, line) {
  if (line == null) return "";
  return `${direction === "UNDER" ? "Under" : "Over"} ${Number(line)}`;
}

/** "Rebounds" -> "rebounds", "Anytime TD" -> "anytime TD": a market inside a sentence. */
export function marketWord(label) {
  const s = String(label || "");
  return s.charAt(0).toLowerCase() + s.slice(1);
}

export function oursText(value) {
  if (value == null || Number.isNaN(Number(value))) return "";
  const v = Number(value);
  return Math.abs(v) < 3 ? v.toFixed(2) : v.toFixed(1);
}

export function chanceText(p) {
  return p == null ? "" : `${Math.round(p)}%`;
}

/** "vs SF" at home, "@ NYG" away, from "SF @ NYG" and the player's team. */
export function opponentText(matchup, teamAbbr, isHome) {
  const [away, home] = String(matchup || "").split(" @ ");
  if (!away || !home) return "";
  if (isHome ?? teamAbbr === home) return `vs ${away}`;
  return `@ ${home}`;
}

const pad = (n) => String(n).padStart(2, "0");
export const dayKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** "Thu" for a game on another day, null for today. */
export function dayWord(iso, now = new Date()) {
  if (!iso || iso === dayKey(now)) return null;
  const d = localDate(iso);
  return d ? d.toLocaleDateString("en-US", { weekday: "short" }) : null;
}

function clock(d) {
  const h = d.getHours();
  return `${h % 12 || 12}:${pad(d.getMinutes())}${h >= 12 ? "p" : "a"}`;
}

/** A game's start the way a sheet prints it: "7:00p", "Thu 7:00p", or "Thu 8:15p ET" without an instant. */
export function sheetTime(game, now = new Date()) {
  const d = startDate(game);
  if (d) {
    const day = dayKey(d) === dayKey(now) ? null : d.toLocaleDateString("en-US", { weekday: "short" });
    return [day, clock(d)].filter(Boolean).join(" ");
  }
  const m = /^(\d{1,2}):(\d{2})/.exec(game?.kickoff_time || "");
  const day = dayWord(game?.game_date, now);
  if (!m) return day || "";
  const h = Number(m[1]);
  return [day, `${h % 12 || 12}:${m[2]}${h >= 12 ? "p" : "a"} ET`].filter(Boolean).join(" ");
}

/** "Wed Dec 2". */
export function dateline(now = new Date()) {
  return now.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" }).replace(",", "");
}

/** Whole minutes since an ISO time, or null. */
export function minutesSince(iso, now = new Date()) {
  const t = iso ? new Date(iso).getTime() : NaN;
  return Number.isNaN(t) ? null : Math.max(0, Math.floor((now.getTime() - t) / 60000));
}

// How late a league's results can be before the sheet says so. NFL box
// scores land the next morning, so it gets longer (DESIGN.md, "Masthead").
const LATE_HOURS = { nfl: 12 };

/** League ids from GET /status whose results are later than they should be. */
export function lateLeagues(status, now = new Date()) {
  return Object.entries(status?.leagues ?? {})
    .filter(([id, s]) => {
      if (!s?.results_waiting || !s.results_due_since) return false;
      const hours = (now.getTime() - new Date(s.results_due_since).getTime()) / 3600000;
      return hours > (LATE_HOURS[id] ?? 6);
    })
    .map(([id]) => id);
}

/** "NBA", "NBA and La Liga", "NBA, NHL and La Liga". */
export function joinNames(names) {
  if (names.length < 2) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

const posted = (p) => Boolean(p.line_book);

/**
 * Home's top plays: up to n, soonest game day first (tonight's slate leads),
 * posted lines before stand-in ones, then by chance. Half overs and half
 * unders where both exist: the model leans under on skewed stats, so a
 * straight list is often all unders, which hides the overs it also likes.
 */
export function homePlays(all, n) {
  const days = [...new Set(all.map((p) => p.game_date).filter(Boolean))].sort();
  let pool = [];
  for (const d of days) {
    pool = pool.concat(all.filter((p) => p.game_date === d));
    if (pool.length >= n * 2) break;
  }
  if (!days.length) pool = all;
  const order = (a, b) => String(a.game_date ?? "").localeCompare(String(b.game_date ?? ""))
    || Number(posted(b)) - Number(posted(a))
    || (b.probability ?? 0) - (a.probability ?? 0);
  pool = [...pool].sort(order);
  const overs = pool.filter((p) => p.direction === "OVER");
  const unders = pool.filter((p) => p.direction !== "OVER");
  const half = Math.ceil(n / 2);
  const takeO = Math.min(overs.length, Math.max(half, n - unders.length));
  const takeU = Math.min(unders.length, n - takeO);
  return [...overs.slice(0, takeO), ...unders.slice(0, takeU)].sort(order);
}

/** Hot & Cold dots, oldest first: "over", "under" or "push" per game. */
export function formMarks(values, line, n = 10) {
  return (values ?? []).slice(0, n).reverse().map((v) => (v > line ? "over" : v < line ? "under" : "push"));
}
