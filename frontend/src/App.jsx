// src/App.jsx
import React, { useCallback, useState } from "react";
import { BrowserRouter as Router, Routes, Route, useLocation } from "react-router-dom";

import Sidebar from "./components/Sidebar.jsx";
import Navbar from "./components/Navbar.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import ProtectedRoute from "./components/ProtectedRoute.jsx";

import ProjectionPage from "./pages/ProjectionPage.jsx";
import MatchupsPage from "./pages/MatchupsPage.jsx";
import TopPicksPage from "./pages/TopPicksPage.jsx";
import MatchupPage from "./pages/MatchupPage.jsx";
import BetHistoryPage from "./pages/BetHistoryPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";

import Spinner from "./components/ui/Spinner.jsx";
import { useAuth } from "./contexts/AuthContext.jsx";
import { initialLeague, rememberLeague } from "./utils/league.js";

const PAGE_META = {
  "/": { title: "Matchups", subtitle: "This week's games — pick one to build props" },
  "/top-picks": {
    title: "Top Picks",
    subtitle: "Where the model most disagrees with recent form",
  },
  "/projections": { title: "Projections", subtitle: "Single player or team lookup" },
  "/history": { title: "Bet History", subtitle: "Every prop you've tracked" },
  "/settings": { title: "Settings", subtitle: "Preferences and account" },
};

function Shell({ league, setLeague }) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const location = useLocation();
  // Matchup detail is a dynamic path, so it can't be a literal key above.
  const meta = location.pathname.startsWith("/matchups/")
    ? { title: "Build props", subtitle: "Select players and markets for this game" }
    : PAGE_META[location.pathname] || { title: "Field Day" };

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
            {/* Matchups is the landing page: picking a game is what scopes
                every downstream selection, so it comes before the single-prop
                lookup rather than after it. */}
            <Route
              path="/"
              element={
                <ErrorBoundary>
                  <MatchupsPage league={league} />
                </ErrorBoundary>
              }
            />
            {/* /matchups kept as an alias so the "All matchups" back-link and
                any bookmark both land somewhere real. */}
            <Route
              path="/matchups"
              element={
                <ErrorBoundary>
                  <MatchupsPage league={league} />
                </ErrorBoundary>
              }
            />
            <Route
              path="/matchups/:league/:gameId"
              element={
                <ErrorBoundary>
                  <MatchupPage />
                </ErrorBoundary>
              }
            />
            <Route
              path="/top-picks"
              element={
                <ErrorBoundary>
                  <TopPicksPage league={league} />
                </ErrorBoundary>
              }
            />
            <Route
              path="/projections"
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
  // Was a hardcoded "nba", which opened every September visit on a league with
  // no games. See utils/league.js for the rule.
  const [league, setLeagueState] = useState(initialLeague);
  const setLeague = useCallback((next) => {
    setLeagueState(next);
    rememberLeague(next);
  }, []);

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
