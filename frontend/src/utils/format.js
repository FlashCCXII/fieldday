// src/utils/format.js
//
// Single place for number presentation. Previously formatting was inlined in
// two components with ad-hoc Math.round(x * 10) / 10 calls.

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

  if (statKey === "SPREAD") return num > 0 ? `+${num.toFixed(1)}` : num.toFixed(1);

  // Rate markets carry a unit. Without the sign a projected 64.2 sits in the
  // same grid as 64.2 rushing yards and reads as a count.
  if (statKey === "COMPLETION_PCT") return `${num.toFixed(1)}%`;

  // ANYTIME_TD is a yes/no market, so the stored number is the EXPECTED
  // touchdown count, not a score. Two decimals because the interesting range
  // is 0.1 to 0.8 and one decimal collapses most of it.
  if (statKey === "ANYTIME_TD") return num.toFixed(2);

  return Number.isInteger(num) ? String(num) : num.toFixed(1);
}

export function formatSignedLine(direction, line) {
  if (line === null || line === undefined || line === "") return null;
  const label = direction === "UNDER" ? "Under" : "Over";
  return `${label} ${Number(line)}`;
}
