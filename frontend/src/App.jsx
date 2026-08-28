// src/App.jsx
import React, { useState } from "react";
import { BrowserRouter as Router, Routes, Route, useLocation } from "react-router-dom";

import Sidebar from "./components/Sidebar.jsx";
import Navbar from "./components/Navbar.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import ProtectedRoute from "./components/ProtectedRoute.jsx";

import ProjectionPage from "./pages/ProjectionPage.jsx";
import BetHistoryPage from "./pages/BetHistoryPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";

import Spinner from "./components/ui/Spinner.jsx";
import { useAuth } from "./contexts/AuthContext.jsx";

const PAGE_META = {
  "/": { title: "Projections", subtitle: "Player & team prop projection engine" },
  "/history": { title: "Bet History", subtitle: "Every prop you've tracked" },
  "/settings": { title: "Settings", subtitle: "Preferences and account" },
};

function Shell({ league, setLeague }) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const location = useLocation();
  const meta = PAGE_META[location.pathname] || { title: "Field Day" };

  return (
    <div className="flex min-h-screen bg-canvas text-content">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-accent focus:px-3 focus:py-2 focus:text-sm focus:text-accent-fg"
      >
        Skip to content
      </a>

      <Sidebar
        league={league}
        setLeague={setLeague}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Navbar
          title={meta.title}
          subtitle={meta.subtitle}
          onOpenMobileNav={() => setMobileNavOpen(true)}
        />

        {/* Single <main> landmark. Previously App and ProjectionPage each
            rendered one, nesting two main elements. */}
        <main id="main-content" className="mx-auto w-full max-w-5xl flex-1 px-4 py-6 sm:px-6">
          <Routes>
            <Route
              path="/"
              element={
                <ErrorBoundary>
                  <ProjectionPage league={league} />
                </ErrorBoundary>
              }
            />
            <Route
              path="/history"
              element={
                <ProtectedRoute>
                  <ErrorBoundary>
                    <BetHistoryPage />
                  </ErrorBoundary>
                </ProtectedRoute>
              }
            />
            <Route
              path="/settings"
              element={
                <ProtectedRoute>
                  <ErrorBoundary>
                    <SettingsPage league={league} setLeague={setLeague} />
                  </ErrorBoundary>
                </ProtectedRoute>
              }
            />
          </Routes>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  const { loading } = useAuth();
  const [league, setLeague] = useState("nba");

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas">
        <Spinner size="lg" label="Loading Field Day" />
      </div>
    );
  }

  return (
    <Router>
      <Shell league={league} setLeague={setLeague} />
    </Router>
  );
}
