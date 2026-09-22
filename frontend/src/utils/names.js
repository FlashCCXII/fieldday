// src/utils/names.js

/** "Christian McCaffrey Jr." -> "CM". Suffixes don't count as a surname. */
export function initials(name) {
  const parts = String(name || "").replace(/\b(Jr|Sr|II|III|IV)\.?$/i, "").trim().split(/\s+/);
  if (!parts[0]) return "?";
  const first = parts[0][0];
  const last = parts.length > 1 ? parts[parts.length - 1][0] : "";
  return (first + last).toUpperCase();
}
