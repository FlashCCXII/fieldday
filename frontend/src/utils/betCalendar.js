// src/utils/betCalendar.js
//
// Which day a slip belongs on, and how a day sums up. Pure, so the rules are
// testable apart from the calendar component.
//
// DATE RULE (two bases, toggled in the UI):
//   "game"   (default) - the day the slip's result was DECIDED:
//              LOST    -> the game day of its earliest losing leg (a parlay
//                         is dead from that moment)
//              settled -> the latest game day among its legs
//            Bets settle automatically the MORNING AFTER a game, so the
//            settled timestamp would put Sunday's results on Monday; the
//            game date is the "how'd I do today" day. Falls back to the
//            settled timestamp, then the placement time, when a leg has no
//            game linked.
//            Unsettled slips have no game-day yet: they're listed under the
//            calendar as "Open", not placed on a guessed day.
//   "placed" - the day the slip was tracked (viewer's local date).

const pad = (n) => String(n).padStart(2, "0");

export function localKey(value) {
  if (!value) return null;
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return null;
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function legDay(bet) {
  return bet.game_date || localKey(bet.settled_at) || localKey(bet.created_at);
}

export function slipDay(slip, basis = "game") {
  if (basis === "placed") return localKey(slip.created_at);
  if (slip.result === "PENDING") return null;
  const legs = slip.bets ?? [];
  if (slip.result === "LOST") {
    const lost = legs.filter((b) => b.status === "LOST").map(legDay).filter(Boolean).sort();
    if (lost.length) return lost[0];
  }
  const days = legs.map(legDay).filter(Boolean).sort();
  return days.length ? days[days.length - 1] : localKey(slip.created_at);
}

/** { "2026-10-04": { slips: [...], won, lost, push, pending, tone } } */
export function byDay(slips, basis = "game") {
  const out = {};
  const open = [];
  for (const s of slips ?? []) {
    const day = slipDay(s, basis);
    if (!day) {
      open.push(s);
      continue;
    }
    const d = (out[day] ??= { slips: [], won: 0, lost: 0, push: 0, pending: 0 });
    d.slips.push(s);
    if (s.result === "WON") d.won += 1;
    else if (s.result === "LOST") d.lost += 1;
    else if (s.result === "PENDING") d.pending += 1;
    else d.push += 1;                         // PUSH and VOID: no result either way
  }
  for (const d of Object.values(out)) d.tone = tone(d);
  return { days: out, open };
}

/** positive | negative | mixed | neutral | pending */
export function tone({ won, lost, pending }) {
  if (won && !lost) return "positive";
  if (lost && !won) return "negative";
  if (won && lost) return "mixed";
  if (pending) return "pending";
  return "neutral";
}

/** 6x7 grid of Date objects (Sunday first) covering the month of `month`. */
export function monthGrid(month) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(first);
  start.setDate(1 - first.getDay());
  return Array.from({ length: 42 }, (_, i) => {
    const d = new Date(start);
    d.setDate(start.getDate() + i);
    return d;
  });
}
