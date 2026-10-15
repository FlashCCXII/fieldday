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
import {
  login as loginAPI,
  register as registerAPI,
  signInWithGoogle,
  logout as logoutAPI,
  onAuthStateChange,
} from "../services/auth.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(null);
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const queryClient = useQueryClient();

  useEffect(() => {
    const unsubscribe = onAuthStateChange((authData) => {
      if (authData) {
        setToken(authData.token);
        setUser(authData.user);
      } else {
        setToken(null);
        setUser(null);
      }
      setLoading(false);
    });
    return () => unsubscribe();
  }, []);

  const value = useMemo(
    () => ({
      token,
      user,
      loading,
      isAuthenticated: !!token,
      login: async (email, password) => (await loginAPI(email, password)).user,
      // The sign-up form's age box is recorded with the new account. If that
      // request fails, AgeGate asks again - nothing is assumed.
      signup: async (email, password, { ageConfirmed = false } = {}) => {
        const result = await registerAPI(email, password);
        if (ageConfirmed) {
          try {
            await api.post("/me/age-confirmation", { confirmed: true }, result.token);
          } finally {
            queryClient.invalidateQueries({ queryKey: ["social"] });
          }
        }
        return result.user;
      },
      googleSignIn: async () => (await signInWithGoogle()).user,
      logout: () => logoutAPI(),
    }),
    [token, user, loading, queryClient]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
