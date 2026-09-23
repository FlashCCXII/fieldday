// src/hooks/useLeagues.js
//
// The leagues the server serves (GET /leagues, from backend/core/leagues.py),
// so the switcher is a list the app is given rather than literals it has to
// keep in step. The fallback is only what renders before the first response:
// the league decides the very first fetch, and that shouldn't wait on this.

import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api.js";

export const FALLBACK_LEAGUES = [
  { id: "nfl", name: "NFL", short_name: "NFL", sport: "football" },
  { id: "nba", name: "NBA", short_name: "NBA", sport: "basketball" },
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
