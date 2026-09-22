// src/utils/color.js
//
// Small colour helpers for data-driven colours (team colours arrive from the
// API at runtime, so they can't be Tailwind classes).

export function hexToRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** WCAG relative luminance, 0 (black) to 1 (white). */
export function luminance(hex) {
  const rgb = hexToRgb(hex);
  if (!rgb) return null;
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * White or near-black, whichever reads better on `hex`.
 *
 * Team colours run from near-white (a few alternates) to near-black, so a
 * fixed text colour would be unreadable on some badges.
 */
export function readableOn(hex) {
  const l = luminance(hex);
  if (l == null) return null;
  const contrastWhite = 1.05 / (l + 0.05);
  const contrastInk = (l + 0.05) / (0.012 + 0.05); // ~#1D1519
  return contrastWhite >= contrastInk ? "#FFFFFF" : "#1D1519";
}

export function withAlpha(hex, alpha) {
  const rgb = hexToRgb(hex);
  return rgb ? `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${alpha})` : null;
}
