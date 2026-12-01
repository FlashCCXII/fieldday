// How far a projection sits from the POSTED line. Same thresholds as
// backend/core/line_gap.py: 40%+ of the line is "major" (not featured), 25%+
// is "noticeable". Lines under 5 are left out, since every gap on a 0.5 or
// 1.5 line looks huge in percent.
export const MIN_LINE = 5;
export const NOTICEABLE = 0.25;
export const MAJOR = 0.4;

export function lineGap(projected, postedLine) {
  const p = Number(projected);
  const l = Number(postedLine);
  if (projected == null || postedLine == null || !Number.isFinite(p) || !Number.isFinite(l) || l < MIN_LINE) {
    return null;
  }
  const gap = Math.abs(p - l) / l;
  if (gap >= MAJOR) return "major";
  if (gap >= NOTICEABLE) return "noticeable";
  return null;
}
