// src/App.jsx
import React, { useCallback, useState } from "react";
import { BrowserRouter as Router, Navigate, Route, Routes } from "react-router-dom";

import AppShell from "./components/layout/AppShell.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import ProtectedRoute from "./components/ProtectedRoute.jsx";
import Splash from "./components/brand/Splash.jsx";

import HomePage from "./pages/HomePage.jsx";
import MatchupsPage from "./pages/MatchupsPage.jsx";
import MatchupPage from "./pages/MatchupPage.jsx";
import TopPicksPage from "./pages/TopPicksPage.jsx";
import ProjectionPage from "./pages/ProjectionPage.jsx";
import BetHistoryPage from "./pages/BetHistoryPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";
import DesignSystemPage from "./pages/DesignSystemPage.jsx";

import { useAuth } from "./contexts/AuthContext.jsx";
import { initialLeague, rememberLeague } from "./utils/league.js";

const guarded = (el) => <ErrorBoundary>{el}</ErrorBoundary>;

export default function App() {
  const { loading } = useAuth();
  // Opens on the user's last league, else whichever is in season - never a
  // hardcoded one. See utils/league.js.
  const [league, setLeagueState] = useState(initialLeague);
  const setLeague = useCallback((next) => {
    setLeagueState(next);
    rememberLeague(next);
  }, []);

  if (loading) return <Splash />;

  return (
    <Router>
      <AppShell league={league} setLeague={setLeague}>
        <Routes>
          <Route path="/" element={guarded(<HomePage league={league} />)} />
          <Route path="/games" element={guarded(<MatchupsPage league={league} />)} />
          {/* Old paths kept so bookmarks and links still land somewhere real. */}
          <Route path="/matchups" element={<Navigate to="/games" replace />} />
          <Route path="/matchups/:league/:gameId" element={guarded(<MatchupPage />)} />
          <Route path="/picks" element={guarded(<TopPicksPage league={league} />)} />
          <Route path="/top-picks" element={<Navigate to="/picks" replace />} />
          <Route path="/projections" element={guarded(<ProjectionPage league={league} />)} />
          <Route path="/design" element={guarded(<DesignSystemPage />)} />
          <Route path="/history" element={<ProtectedRoute>{guarded(<BetHistoryPage />)}</ProtectedRoute>} />
          <Route path="/settings"
                 element={<ProtectedRoute>{guarded(<SettingsPage league={league} setLeague={setLeague} />)}</ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppShell>
    </Router>
  );
}
