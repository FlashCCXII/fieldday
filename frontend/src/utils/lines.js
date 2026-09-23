// src/utils/lines.js

/**
 * The line to price right now. A half-point value - every stepper click lands
 * on one, and half-points are the ladder's rungs - is used immediately, since
 * pricing it is a lookup. Anything else (mid-typing "6", "65", "65.") waits for
 * the debounced value so it doesn't fire a request per keystroke.
 */
export function priceLine(line, debounced) {
  const n = Number(line);
  if (line !== "" && line != null && !Number.isNaN(n) && Math.abs(Math.abs(n % 1) - 0.5) < 1e-9) {
    return line;
  }
  return debounced;
}

/** Round to the nearest half, which is how lines are posted. */
export function toHalfPoint(value) {
  if (value == null || Number.isNaN(Number(value))) return "";
  return String(Math.round(Number(value) * 2) / 2);
}

/**
 * The next line up (dir = 1) or down (dir = -1) from `value`. With a ladder,
 * moves between half-point rungs (57.5 -> 58.5); from a whole number it snaps
 * to the nearest rung in that direction. Without one, steps by 0.5.
 */
export function nextLine(value, dir, { ladder, allowNegative = false } = {}) {
  const v = Number.isNaN(Number(value)) || value === "" || value == null ? null : Number(value);
  let next;
  if (ladder) {
    if (v == null) return String(ladder.fair_line);
    const grid = Math.floor(v) + 0.5;                // the .5 line at or below v
    if (dir > 0) next = grid > v ? grid : grid + ladder.step;
    else next = grid < v ? grid : grid - ladder.step;
  } else {
    next = Math.round(((v ?? 0) + dir * 0.5) * 2) / 2;
  }
  const floor = allowNegative ? -Infinity : ladder ? 0.5 : 0;
  return String(Math.max(floor, next));
}

/** {over, under} displayed percentages for `line`, or null if it's not a rung. */
export function ladderLookup(ladder, line) {
  if (!ladder || line == null || Number.isNaN(Number(line))) return null;
  const idx = (Number(line) - ladder.start) / ladder.step;
  const i = Math.round(idx);
  if (Math.abs(idx - i) > 1e-6 || i < 0 || i >= ladder.over_pct.length) return null;
  return { over: ladder.over_pct[i], under: ladder.under_pct[i] };
}

/** Same bands as core/projection_math.describe_likelihood. A label, not maths. */
export function describeLikelihood(pct) {
  if (pct == null) return null;
  if (pct >= 80) return "Near Guarantee";
  if (pct >= 60) return "Likely";
  if (pct >= 40) return "Possible";
  return "Unlikely";
}
