// src/utils/trends.js - Hot & Cold windows (item 26a), mirroring backend hub/discovery.windows.

/** The record for one window, from the server's `windows` (or the values). */
export function windowOf(t, n) {
  const w = t.windows?.[n === 5 ? "last5" : "last10"];
  if (w) return w;
  const part = (t.values ?? []).slice(0, n);
  const overs = part.filter((v) => v > t.line).length;
  const unders = part.filter((v) => v < t.line).length;
  const enough = part.length >= (n === 5 ? 5 : 6);
  return { games: part.length, overs, unders, hot: enough && overs >= 0.8 * part.length, cold: enough && unders >= 0.8 * part.length };
}
