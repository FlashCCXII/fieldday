// src/hooks/useLeagues.js
//
// The leagues the server serves (GET /leagues, from backend/core/leagues.py),
// so the switcher is a list the app is given rather than literals it has to
// keep in step. The fallback is only what renders before the first response:
// the league decides the very first fetch, and that shouldn't wait on this.

import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api.js";

export const FALLBACK_LEAGUES = [
  { id: "nfl", name: "NFL", short_name: "NFL", sport: "football", storage: "legacy", markets: ["player", "team"] },
  { id: "nba", name: "NBA", short_name: "NBA", sport: "basketball", storage: "legacy", markets: ["player", "team"] },
];

export function useLeagues() {
  const q = useQuery({
    queryKey: ["leagues"],
    queryFn: () => api.get("/leagues"),
    staleTime: 6 * 60 * 60 * 1000,
    placeholderData: FALLBACK_LEAGUES,
  });
  const list = Array.isArray(q.data) && q.data.length ? q.data : FALLBACK_LEAGUES;
  return { leagues: list, loaded: q.isSuccess && !q.isPlaceholderData };
}

/**
 * One league's entry. `storage === "gamelines"` means its data comes from the
 * league-generic /leagues/{id}/... routes (CFB); `markets` without "player"
 * means game lines only (no rosters, props or Top Picks).
 */
export function useLeagueMeta(id) {
  const { leagues } = useLeagues();
  const meta = leagues.find((l) => l.id === id);
  return {
    ...(meta ?? { id, short_name: String(id || "").toUpperCase(), storage: "legacy", markets: ["player", "team"] }),
    isGameLines: meta?.storage === "gamelines",
    hasPlayers: (meta?.markets ?? ["player"]).includes("player"),
  };
}
