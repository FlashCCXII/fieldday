// src/utils/spread.js
//
// Spreads: BOOK style on screen, MARGIN at the API.
//
// The API and settlement work in margin (+7 = "this team wins by 7"), because
// then a spread settles like any other over/under. Bettors read the book
// convention the other way round (-7 = "favoured by 7"). Showing margins
// raw made every team-panel spread look backwards - Navy favoured by 7
// appeared as "Navy +7" (reported on UAB @ Navy, Sept 2026).
//
// Rule: every spread a person SEES or TYPES is book style; convert with
// toApiLine() at the boundary (pricing, tracking a bet) and back with
// bookFromMargin() for values the API returns. OVER at margin m is the same
// bet as "covers" at book -m, so direction needs no conversion - only labels.

export const isSpread = (prop) => String(prop || "").toUpperCase() === "SPREAD";

/** API margin -> book spread. */
export function bookFromMargin(margin) {
  if (margin === null || margin === undefined || margin === "" || Number.isNaN(Number(margin))) return null;
  const b = -Number(margin);
  return Object.is(b, -0) ? 0 : b;
}

/** A line the user entered -> what the API expects, for this market. */
export function toApiLine(prop, line) {
  if (!isSpread(prop) || line === "" || line === null || line === undefined || Number.isNaN(Number(line))) {
    return line;
  }
  const m = -Number(line);
  return String(Object.is(m, -0) ? 0 : m);
}

/** "-7", "+3.5", "PK". */
export function formatBookSpread(book) {
  if (book === null || book === undefined || Number.isNaN(Number(book))) return "—";
  const n = Number(book);
  if (n === 0) return "PK";
  return n > 0 ? `+${n}` : `−${Math.abs(n)}`;
}

/** Direction labels: spreads cover or don't; everything else is over/under. */
export function directionLabels(prop) {
  if (isYesNo(prop)) return { OVER: "Yes", UNDER: "No", OVER_SHORT: "Yes", UNDER_SHORT: "No" };
  return isSpread(prop)
    ? { OVER: "Covers", UNDER: "Doesn't cover", OVER_SHORT: "Cov", UNDER_SHORT: "No" }
    : null;
}

/** Moneyline: "does this team win" - no line, no over/under. */
export const isMoneyline = (prop) => String(prop || "").toUpperCase() === "MONEYLINE";

/** Yes/no markets (soccer draw, both teams score): no line, OVER = yes. */
export const isYesNo = (prop) => ["DRAW", "BTTS"].includes(String(prop || "").toUpperCase());
