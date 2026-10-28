// src/hooks/useEntitlements.js - your plan (backend billing/entitlements.py)
// and the admin grant tools (billing/routes.py). The server decides; this only
// reads the answer to draw plan badges and locks.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";

function useAuthed() {
  const { token, isAuthenticated } = useAuth();
  return { token, enabled: Boolean(isAuthenticated && token) };
}

export function useEntitlements() {
  const { token, enabled } = useAuthed();
  return useQuery({ enabled, queryKey: ["entitlements", token], queryFn: () => api.get("/me/entitlements", token),
                    staleTime: 5 * 60 * 1000 });
}

export function useAdminGrants(email) {
  const { token, enabled } = useAuthed();
  const q = email ? `?email=${encodeURIComponent(email)}` : "";
  return useQuery({ enabled, queryKey: ["admin", "grants", email, token], queryFn: () => api.get(`/admin/grants${q}`, token) });
}

export function useAdminAudit() {
  const { token, enabled } = useAuthed();
  return useQuery({ enabled, queryKey: ["admin", "audit", token], queryFn: () => api.get("/admin/audit", token) });
}

export function useGrantMutations() {
  const { token } = useAuthed();
  const qc = useQueryClient();
  const done = () => {
    qc.invalidateQueries({ queryKey: ["admin"] });
    qc.invalidateQueries({ queryKey: ["entitlements"] });
  };
  return {
    grant: useMutation({ mutationFn: (body) => api.post("/admin/grants", body, token), onSuccess: done }),
    revoke: useMutation({ mutationFn: ({ id, reason }) => api.post(`/admin/grants/${id}/revoke`, { reason }, token),
                          onSuccess: done }),
  };
}

// Stripe (backend billing/stripe_billing.py). Checkout and the portal are
// Stripe-hosted pages: we get a URL and leave the site; card details never
// touch Field Day.
export function useBilling() {
  const { token } = useAuthed();
  const qc = useQueryClient();
  const go = (r) => { if (r?.url) window.location.assign(r.url); };
  return {
    checkout: useMutation({ mutationFn: (interval) => api.post("/billing/checkout", { interval }, token), onSuccess: go }),
    portal: useMutation({ mutationFn: () => api.post("/billing/portal", {}, token), onSuccess: go }),
    sync: useMutation({ mutationFn: (sessionId) => api.post("/billing/sync", { session_id: sessionId }, token),
                        onSettled: () => qc.invalidateQueries({ queryKey: ["entitlements"] }) }),
  };
}
