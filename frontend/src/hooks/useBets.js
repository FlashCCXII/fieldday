// src/hooks/useBets.js
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";

export function useBets() {
  const { token, isAuthenticated } = useAuth();

  return useQuery({
    enabled: Boolean(isAuthenticated && token),
    queryKey: ["bets", token],
    queryFn: () => api.get("/bets/me", token),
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
