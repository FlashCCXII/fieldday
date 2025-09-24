// src/hooks/useAuth.js
import { useState, useEffect } from 'react';
import { login as loginAPI, register as registerAPI, signInWithGoogle, logout as logoutAPI, onAuthStateChange } from '../services/auth.js';

export const useAuth = () => {
  const [token, setToken] = useState(() => localStorage.getItem('authToken') || null);
  const [user, setUser] = useState(() => {
    const storedUser = localStorage.getItem('user');
    return storedUser ? JSON.parse(storedUser) : null;
  });
  const [loading, setLoading] = useState(true);

  // Listen for auth state changes
  useEffect(() => {
    const unsubscribe = onAuthStateChange((authData) => {
      if (authData) {
        setToken(authData.token);
        setUser(authData.user);
        localStorage.setItem('authToken', authData.token);
        localStorage.setItem('user', JSON.stringify(authData.user));
      } else {
        setToken(null);
        setUser(null);
        localStorage.removeItem('authToken');
        localStorage.removeItem('user');
      }
      setLoading(false);
    });

    return () => unsubscribe();
  }, []);

  const login = async (email, password) => {
    try {
      const response = await loginAPI(email, password);
      return response.user;
    } catch (error) {
      throw error;
    }
  };

  const signup = async (email, password) => {
    try {
      const response = await registerAPI(email, password);
      return response.user;
    } catch (error) {
      throw error;
    }
  };

  const googleSignIn = async () => {
    try {
      const response = await signInWithGoogle();
      return response.user;
    } catch (error) {
      throw error;
    }
  };

  const logout = async () => {
    try {
      await logoutAPI();
    } catch (error) {
      throw error;
    }
  };

  return {
    token,
    user,
    login,
    signup,
    googleSignIn,
    logout,
    isAuthenticated: !!token,
    loading,
  };
};
