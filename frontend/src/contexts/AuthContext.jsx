// src/contexts/AuthContext.jsx
//
// Single source of truth for auth state.
//
// Previously `useAuth()` was called independently in both App and Navbar, so
// two separate Firebase onIdTokenChanged listeners registered against two
// separate copies of React state. They happened to stay in sync, but nothing
// guaranteed it. One provider, one listener, one state.

import React, { createContext, useContext, useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api.js";

const AuthContext = createContext(null);

// Firebase (about a quarter of the old single bundle) loads on demand (Dec 2026): most visitors
// aren't signed in, and every page used to wait for it before showing anything. A flag in
// localStorage, written whenever Firebase reports, says whether to wait: set, the splash shows
// until Firebase answers, as before; unset, the page renders signed out at once and Firebase
// loads alongside, in case a session predates the flag. Pages that need an account wait for the
// answer either way (`checked`, ProtectedRoute).
const HINT = "fieldday.signedIn";
const loadAuth = () => import("../services/auth.js");

function readHint() {
  try {
    return window.localStorage.getItem(HINT) === "1";
  } catch {
    return false;
  }
}

function writeHint(on) {
  try {
    if (on) window.localStorage.setItem(HINT, "1");
    else window.localStorage.removeItem(HINT);
  } catch {
    // Private mode or storage off: every visit just loads Firebase alongside the page.
  }
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(null);
  const [user, setUser] = useState(null);
  const [checked, setChecked] = useState(false);
  const [expectUser] = useState(readHint);
  const queryClient = useQueryClient();

  useEffect(() => {
    let unsubscribe = () => {};
    let cancelled = false;
    loadAuth()
      .then(({ onAuthStateChange }) => {
        if (cancelled) return;
        unsubscribe = onAuthStateChange((authData) => {
          if (authData) {
            setToken(authData.token);
            setUser(authData.user);
          } else {
            setToken(null);
            setUser(null);
          }
          writeHint(Boolean(authData));
          setChecked(true);
        });
      })
      // The chunk didn't load (offline, a deploy mid-visit): carry on signed out, not a splash forever.
      .catch(() => !cancelled && setChecked(true));
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);
  const loading = expectUser && !checked;

  const value = useMemo(
    () => ({
      token,
      user,
      loading,
      checked,
      isAuthenticated: !!token,
      login: async (email, password) => (await (await loadAuth()).login(email, password)).user,
      // The sign-up form's age box is recorded with the new account. If that
      // request fails, AgeGate asks again - nothing is assumed.
      signup: async (email, password, { ageConfirmed = false } = {}) => {
        const result = await (await loadAuth()).register(email, password);
        if (ageConfirmed) {
          try {
            await api.post("/me/age-confirmation", { confirmed: true }, result.token);
          } finally {
            queryClient.invalidateQueries({ queryKey: ["social"] });
          }
        }
        return result.user;
      },
      googleSignIn: async () => (await (await loadAuth()).signInWithGoogle()).user,
      logout: async () => (await loadAuth()).logout(),
    }),
    [token, user, loading, checked, queryClient]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
