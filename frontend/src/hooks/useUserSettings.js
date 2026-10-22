// src/hooks/useUserSettings.js - settings stored on the user (backend
// core/user_settings.py), so they follow the user across devices.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";

export const SETTINGS_DEFAULTS = { default_picks_view: "calendar", dev_mode: false, can_use_dev_mode: false };

export function useUserSettings() {
  const { token, isAuthenticated } = useAuth();
  const qc = useQueryClient();
  const key = ["settings", token];
  const q = useQuery({ enabled: Boolean(isAuthenticated && token), queryKey: key,
                       queryFn: () => api.get("/me/settings", token), staleTime: 10 * 60 * 1000 });
  const m = useMutation({
    mutationFn: (patch) => api.patch("/me/settings", patch, token),
    // Optimistic: the toggle moves at once; the server's answer then replaces it.
    onMutate: async (patch) => {
      await qc.cancelQueries({ queryKey: key });
      const prev = qc.getQueryData(key);
      qc.setQueryData(key, { ...SETTINGS_DEFAULTS, ...(prev ?? {}), ...patch });
      return { prev };
    },
    onError: (_e, _p, ctx) => qc.setQueryData(key, ctx?.prev),
    onSuccess: (data) => qc.setQueryData(key, data),
  });
  return { settings: { ...SETTINGS_DEFAULTS, ...(q.data ?? {}) }, loaded: q.isSuccess, update: m.mutate, saving: m.isPending };
}
