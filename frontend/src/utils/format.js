// src/utils/format.js
//
// Single place for number presentation. Previously formatting was inlined in
// two components with ad-hoc Math.round(x * 10) / 10 calls.

import { bookFromMargin, formatBookSpread } from "./spread.js";

export function formatNumber(value, decimals = 1) {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (Number.isNaN(num)) return "—";
  return num.toFixed(decimals);
}

export function formatStatValue(statKey, value) {
  if (value === null || value === undefined || value === "") return "—";

  // Non-numeric props (MONEYLINE resolves to a team name).
  if (typeof value === "string" && Number.isNaN(Number(value))) return value;

  const num = Number(value);
  if (Number.isNaN(num)) return "—";

  // A zero spread or combined score means "not computed", not a real 0.
  if (num === 0 && (statKey === "COMBINED_SCORE" || statKey === "SPREAD")) return "—";

  // Spread values from the API are margins; people read book style (-7 =
  // favoured). See utils/spread.js.
  if (statKey === "SPREAD") return formatBookSpread(bookFromMargin(num));

  // Rate markets carry a unit. Without the sign a projected 64.2 sits in the
  // same grid as 64.2 rushing yards and reads as a count.
  if (statKey === "COMPLETION_PCT") return `${num.toFixed(1)}%`;
  // Yes/no markets come back as the chance of "yes".
  if (statKey === "DRAW" || statKey === "BTTS") return `${Math.round(num)}%`;

  // ANYTIME_TD is a count now (Oct 2026): projected rush + rec TDs per game,
  // with lines at 0.5 / 1.5 like any other prop. Two decimals - 0.55 vs 0.48
  // is the difference that matters at a 0.5 line.
  if (statKey === "ANYTIME_TD") return num.toFixed(2);
  if (statKey === "YARDS_PER_CARRY") return num.toFixed(1);

  return Number.isInteger(num) ? String(num) : num.toFixed(1);
}

export function formatSignedLine(direction, line) {
  if (line === null || line === undefined || line === "") return null;
  const label = direction === "UNDER" ? "Under" : "Over";
  return `${label} ${Number(line)}`;
}
