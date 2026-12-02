// How far a projection sits from the POSTED line. Same thresholds as
// backend/core/line_gap.py: 40%+ of the line is "major" (not featured), 25%+
// is "noticeable". Under 5, a percent means nothing (every gap on a 0.5 or 1.5
// line looks huge), so the gap is measured in the projection's standard
// deviations: 0.75 sd is major, 0.5 sd noticeable - the percent rule's own
// typical size in sd on bigger lines. No sd, no flag.
export const MIN_LINE = 5;
export const NOTICEABLE = 0.25;
export const MAJOR = 0.4;
export const MAJOR_SDS = 0.75;
export const NOTICEABLE_SDS = 0.5;

export function lineGap(projected, postedLine, sd = null) {
  const p = Number(projected);
  const l = Number(postedLine);
  if (projected == null || postedLine == null || !Number.isFinite(p) || !Number.isFinite(l)) return null;
  if (l < MIN_LINE) {
    const s = Number(sd);
    if (sd == null || !Number.isFinite(s) || s <= 0) return null;
    const gapSds = Math.abs(p - l) / s;
    if (gapSds >= MAJOR_SDS) return "major";
    if (gapSds >= NOTICEABLE_SDS) return "noticeable";
    return null;
  }
  const gap = Math.abs(p - l) / l;
  if (gap >= MAJOR) return "major";
  if (gap >= NOTICEABLE) return "noticeable";
  return null;
}

/** The projection's sd from its "projected + 1 sd" upper bound (the price endpoints), or null. */
export function sdFromBounds(projected, upper) {
  const p = Number(projected);
  const u = Number(upper);
  return projected != null && upper != null && Number.isFinite(p) && Number.isFinite(u) && u > p ? u - p : null;
}

/** A Top Pick's sd: its gap to the line, divided by that gap in sd (backend main.py). */
export function pickSd(pick) {
  const g = Math.abs(Number(pick?.gap_sds));
  const d = Math.abs(Number(pick?.projected) - Number(pick?.line));
  return Number.isFinite(g) && g > 0 && Number.isFinite(d) ? d / g : null;
}
