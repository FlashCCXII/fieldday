// Counts for a list of saved picks (bets, internally). VOID isn't a result.
export const MIN_COMPARE = 30;       // below this the chance-vs-result figure is noise

export function pickStats(bets) {
  const list = bets ?? [];
  const n = (s) => list.filter((b) => b.status === s).length;
  const judged = list.filter((b) => (b.status === "WON" || b.status === "LOST") && b.model_p_hit != null);
  const avg = judged.length ? judged.reduce((a, b) => a + b.model_p_hit, 0) / judged.length : null;
  const hit = judged.length ? (judged.filter((b) => b.status === "WON").length / judged.length) * 100 : null;
  return { won: n("WON"), lost: n("LOST"), push: n("PUSH"), pending: n("PENDING"),
           judged: judged.length, avg, hit };
}
