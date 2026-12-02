// src/hooks/useHub.js - home, Players/Teams and discovery (backend hub/).
//
// Each section is its own query so one slow aggregate never holds up the
// page. Server-side they're precomputed (hub/cache.py); staleTime here
// matches each section's server cadence so the client doesn't re-ask early.

import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";

const qs = (params) =>
  new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== "")).toString();

export function useUpcomingAll() {
  return useQuery({ queryKey: ["hub", "upcoming"], queryFn: () => api.get("/hub/upcoming"), staleTime: 10 * 60 * 1000 });
}

export function usePlayerSearch({ league, q, team, position, injury }) {
  const term = (q || "").trim();
  return useQuery({
    enabled: Boolean(league || term.length >= 2),
    queryKey: ["hub", "players", league, term, team, position, injury],
    queryFn: () => api.get(`/hub/players?${qs({ league, q: term, team, position, injury })}`),
    staleTime: 5 * 60 * 1000,
    placeholderData: (prev) => prev,
  });
}

export function usePlayerDetail(league, id) {
  return useQuery({
    enabled: Boolean(league && id),
    queryKey: ["hub", "player", league, id],
    queryFn: () => api.get(`/hub/players/${league}/${encodeURIComponent(id)}`),
    staleTime: 5 * 60 * 1000,
  });
}

export function useLineHistory(league, id, market) {
  return useQuery({
    enabled: Boolean(league && id && market),
    queryKey: ["hub", "lines", league, id, market],
    queryFn: () => api.get(`/hub/players/${league}/${encodeURIComponent(id)}/lines?market=${encodeURIComponent(market)}`),
    staleTime: 30 * 60 * 1000,
  });
}

export function useTeams(league) {
  return useQuery({
    enabled: Boolean(league),
    queryKey: ["hub", "teams", league],
    queryFn: () => api.get(`/hub/teams?league=${league}`),
    staleTime: 30 * 60 * 1000,
  });
}

export function useTeamDetail(league, id) {
  return useQuery({
    enabled: Boolean(league && id),
    queryKey: ["hub", "team", league, id],
    queryFn: () => api.get(`/hub/teams/${league}/${id}`),
    staleTime: 10 * 60 * 1000,
  });
}

/** The strongest picks across every sport, by probability (backend hub/home.top_picks). */
export function useAllTopPicks() {
  return useQuery({ queryKey: ["hub", "top-picks"], queryFn: () => api.get("/hub/top-picks"), staleTime: 10 * 60 * 1000 });
}

export function useTrends(league = "all") {
  return useQuery({ queryKey: ["hub", "trends", league], queryFn: () => api.get(`/hub/trends?league=${league}`),
                    staleTime: 30 * 60 * 1000 });
}

export function usePopular(window = "week") {
  return useQuery({ queryKey: ["hub", "popular", window], queryFn: () => api.get(`/hub/popular?window=${window}`),
                    staleTime: 10 * 60 * 1000 });
}

export function usePublicUsers(window = "week") {
  const { token, isAuthenticated } = useAuth();
  return useQuery({
    enabled: Boolean(isAuthenticated && token),
    queryKey: ["hub", "users", window, token],
    queryFn: () => api.get(`/hub/users?window=${window}`, token),
    staleTime: 30 * 60 * 1000,
  });
}

/** Play of the Day and its track record (backend hub/play_of_day.py). */
export function usePlayOfDay() {
  return useQuery({ queryKey: ["hub", "potd"], queryFn: () => api.get("/hub/play-of-the-day"), staleTime: 10 * 60 * 1000 });
}

export function usePlayOfDayHistory() {
  return useQuery({ queryKey: ["hub", "potd-history"], queryFn: () => api.get("/hub/play-of-the-day/history"),
                    staleTime: 30 * 60 * 1000 });
}

/** Late results and line freshness per league (backend GET /status, cached 5 min there). */
export function useStatus() {
  return useQuery({ queryKey: ["status"], queryFn: () => api.get("/status"), staleTime: 5 * 60 * 1000 });
}
