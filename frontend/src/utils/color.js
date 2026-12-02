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

const INK = "#14161A";
const WHITE = "#FFFFFF";

/** WCAG contrast ratio between two hex colours. */
export function contrast(a, b) {
  const la = luminance(a);
  const lb = luminance(b);
  if (la == null || lb == null) return null;
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** White or Ink, whichever reads better on `hex`. */
export function readableOn(hex) {
  const w = contrast(hex, WHITE);
  if (w == null) return null;
  return w >= contrast(hex, INK) ? WHITE : INK;
}

function darken(hex, by) {
  const rgb = hexToRgb(hex);
  return `#${rgb.map((v) => Math.round(v * (1 - by)).toString(16).padStart(2, "0")).join("").toUpperCase()}`;
}

/**
 * A team badge's fill, text and edge (DESIGN.md, "Color"). The text is white
 * or Ink, whichever contrasts more. When neither reaches 4.5:1 (Panthers blue
 * is 4.0 with white and 4.5 with Ink, just under), the fill is darkened in
 * small steps until white does, so the team keeps its colour and the
 * abbreviation stays readable. A near-white or near-black fill gets a
 * hairline edge so the badge doesn't vanish into the page in one of the modes.
 */
export function badgeColors(hex) {
  if (!hexToRgb(hex)) return null;
  let fill = hex.toUpperCase().startsWith("#") ? hex.toUpperCase() : `#${hex.toUpperCase()}`;
  let text = readableOn(fill);
  if (contrast(fill, text) < 4.5) {
    for (let by = 0.05; by < 1; by += 0.05) {
      const next = darken(hex, by);
      if (contrast(next, WHITE) >= 4.5) { fill = next; break; }
    }
    text = WHITE;
  }
  const l = luminance(fill);
  return { fill, text, edge: l > 0.8 || l < 0.02 };
}

export function withAlpha(hex, alpha) {
  const rgb = hexToRgb(hex);
  return rgb ? `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${alpha})` : null;
}
