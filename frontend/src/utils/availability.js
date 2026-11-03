// src/utils/availability.js - injury status helpers (item 27d), mirroring backend availability/status.py.

/** "out" | "uncertain" | "info" for a status label. */
export const tone = (status) => {
  const s = String(status || "").toLowerCase();
  if (s.startsWith("out") || s.includes("doubtful") || s.includes("-il") || s === "ir" || s.includes("suspen")) return "out";
  if (s.includes("questionable") || (s.includes("day") && s.includes("to"))) return "uncertain";
  return "info";
};
