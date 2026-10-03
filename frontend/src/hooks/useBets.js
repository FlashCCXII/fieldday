// src/hooks/useBets.js
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";

export function useBets(status = null) {
  const { token, isAuthenticated } = useAuth();
  const query = status ? `?status=${status}` : "";

  return useQuery({
    enabled: Boolean(isAuthenticated && token),
    queryKey: ["bets", token, status],
    queryFn: () => api.get(`/bets/me${query}`, token),
  });
}

/**
 * Bets grouped by the slip they were placed on, each with its slip-level
 * result (backend core/slips.py). Same ["bets", ...] key prefix, so every
 * mutation below refreshes it too.
 */
export function useSlips() {
  const { token, isAuthenticated } = useAuth();
  return useQuery({
    enabled: Boolean(isAuthenticated && token),
    queryKey: ["bets", token, "slips"],
    queryFn: () => api.get("/bets/me/slips", token),
  });
}

export function useTrackBet() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload) => api.post("/bets", payload, token),
    // Bet history should reflect a newly tracked bet without a manual refresh.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bets"] }),
  });
}

/**
 * Submit a whole slip at once.
 *
 * The roster screen builds up several props across several players before the
 * user commits, so this posts them in one request rather than N sequential
 * ones. The backend writes them in a single transaction, so there's no
 * half-saved slip to reconcile in the UI.
 */
export function useTrackBets() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (bets) => api.post("/bets/batch", { bets }, token),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bets"] }),
  });
}

/** Settle every pending bet whose game has finished. Idempotent. */
export function useResolveBets() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: () => api.post("/bets/resolve", {}, token),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bets"] }),
  });
}

/** Manual override, for what auto-resolution can't or shouldn't decide. */
export function useUpdateBetStatus() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, status, actualValue = null }) =>
      api.patch(`/bets/${id}`, { status, actual_value: actualValue }, token),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bets"] }),
  });
}

export function useDeleteBet() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (id) => api.delete(`/bets/${id}`, token),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bets"] }),
  });
}

export function useDeleteSlip() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (slipId) => api.delete(`/bets/slips/${encodeURIComponent(slipId)}`, token),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bets"] }),
  });
}

/** Undo a delete (deletes are soft - backend core/models.Bet.deleted_at). */
export function useRestoreBets() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (ids) => api.post("/bets/restore", { ids }, token),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bets"] }),
  });
}
