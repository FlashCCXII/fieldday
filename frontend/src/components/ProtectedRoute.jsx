// src/components/ProtectedRoute.jsx
import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext.jsx";
import Spinner from "./ui/Spinner.jsx";

// /history and /settings were previously reachable by URL when signed out -
// the sidebar merely hid the links.
export default function ProtectedRoute({ children }) {
  const { isAuthenticated, checked } = useAuth();
  const location = useLocation();

  // Wait for Firebase's answer: a session from before the sign-in flag existed isn't known yet.
  if (!checked) {
    return (
      <div className="flex items-center justify-center py-24">
        <Spinner label="Checking your session" />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/" replace state={{ from: location.pathname }} />;
  }

  return children;
}
