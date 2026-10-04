// src/hooks/useSocial.js - profiles, follows, boards, copy-check (backend core/social.py).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";

function useAuthed() {
  const { token, isAuthenticated } = useAuth();
  return { token, enabled: Boolean(isAuthenticated && token) };
}

export function useMyProfile() {
  const { token, enabled } = useAuthed();
  return useQuery({ enabled, queryKey: ["social", "me", token], queryFn: () => api.get("/me/profile", token) });
}

export function useUpdateProfile() {
  const { token } = useAuthed();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch) => api.patch("/me/profile", patch, token),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["social"] }),
  });
}

export function useAvatar() {
  const { token } = useAuthed();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (dataUrl) => (dataUrl ? api.put("/me/avatar", { data: dataUrl }, token) : api.delete("/me/avatar", token)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["social"] }),
  });
}

export function useUserProfile(username) {
  const { token, enabled } = useAuthed();
  return useQuery({
    enabled: enabled && Boolean(username),
    queryKey: ["social", "user", username, token],
    queryFn: () => api.get(`/users/${encodeURIComponent(username)}`, token),
  });
}

export function useUserSlips(username, canView) {
  const { token, enabled } = useAuthed();
  return useQuery({
    enabled: enabled && Boolean(username) && Boolean(canView),
    queryKey: ["social", "slips", username, token],
    queryFn: () => api.get(`/users/${encodeURIComponent(username)}/slips`, token),
  });
}

export function useFollow(username) {
  const { token } = useAuthed();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (follow) =>
      follow
        ? api.post(`/users/${encodeURIComponent(username)}/follow`, {}, token)
        : api.delete(`/users/${encodeURIComponent(username)}/follow`, token),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["social"] }),
  });
}

export function useFollowing() {
  const { token, enabled } = useAuthed();
  return useQuery({ enabled, queryKey: ["social", "following", token], queryFn: () => api.get("/me/following", token) });
}

export function useLeaderboard() {
  const { token, enabled } = useAuthed();
  return useQuery({
    enabled, queryKey: ["social", "boards", token], queryFn: () => api.get("/leaderboard", token),
    staleTime: 5 * 60 * 1000,
  });
}

export function useUserSearch(q) {
  const { token, enabled } = useAuthed();
  const term = (q || "").trim();
  return useQuery({
    enabled: enabled && term.length >= 2,
    queryKey: ["social", "search", term, token],
    queryFn: () => api.get(`/users/search?q=${encodeURIComponent(term)}`, token),
  });
}

export function useCopyCheck() {
  const { token } = useAuthed();
  return useMutation({ mutationFn: (betIds) => api.post("/copy-check", { bet_ids: betIds }, token) });
}
