// src/App.jsx
import React, { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { BrowserRouter as Router, Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";

import AppShell from "./components/layout/AppShell.jsx";
import ScrollManager from "./components/layout/ScrollManager.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import ProtectedRoute from "./components/ProtectedRoute.jsx";
import Splash from "./components/brand/Splash.jsx";

// Home ships with the app; every other page loads when it's opened (Dec 2026: one 786 KB bundle
// before, every page in it for every visitor).
import HomePage from "./pages/HomePage.jsx";

import { useAuth } from "./contexts/AuthContext.jsx";
import { inSeasonLeague, initialLeague, rememberLeague } from "./utils/league.js";
import { useLeagueMeta, useLeagues } from "./hooks/useLeagues.js";

const named = (load, name) => lazy(() => load().then((m) => ({ default: m[name] })));
const MatchupsPage = lazy(() => import("./pages/MatchupsPage.jsx"));
const MatchupPage = lazy(() => import("./pages/MatchupPage.jsx"));
const TopPicksPage = lazy(() => import("./pages/TopPicksPage.jsx"));
const ProjectionPage = lazy(() => import("./pages/ProjectionPage.jsx"));
const PastWeeksPage = lazy(() => import("./pages/PastWeeksPage.jsx"));
const PlayersPage = lazy(() => import("./pages/PlayersPage.jsx"));
const PlayerPage = lazy(() => import("./pages/PlayerPage.jsx"));
const TeamsPage = named(() => import("./pages/TeamsPage.jsx"), "TeamsPage");
const TeamPage = named(() => import("./pages/TeamsPage.jsx"), "TeamPage");
const DiscoverPage = lazy(() => import("./pages/DiscoverPage.jsx"));
const HotColdPage = lazy(() => import("./pages/HotColdPage.jsx"));
const AboutPage = lazy(() => import("./pages/AboutPage.jsx"));
const MeRedirect = named(() => import("./pages/AboutPage.jsx"), "MeRedirect");
const MyPicksPage = lazy(() => import("./pages/MyPicksPage.jsx"));
const CommunityPage = lazy(() => import("./pages/CommunityPage.jsx"));
const ProfilePage = lazy(() => import("./pages/ProfilePage.jsx"));
const SettingsPage = lazy(() => import("./pages/SettingsPage.jsx"));
const DesignSystemPage = lazy(() => import("./pages/DesignSystemPage.jsx"));
const GameLinesPage = lazy(() => import("./pages/GameLinesPage.jsx"));
const TermsPage = lazy(() => import("./pages/legal/TermsPage.jsx"));
const AdminPage = lazy(() => import("./pages/AdminPage.jsx"));
const PlayOfDayHistoryPage = lazy(() => import("./pages/PlayOfDayHistoryPage.jsx"));
const PlaybookPage = lazy(() => import("./pages/PlaybookPage.jsx"));
const PrivacyPage = lazy(() => import("./pages/legal/PrivacyPage.jsx"));
const ResponsibleGamingPage = lazy(() => import("./pages/legal/ResponsibleGamingPage.jsx"));

/** While a page's code loads: the space it will fill, so the footer doesn't jump. */
function PageFallback() {
  return <div className="min-h-[60vh]" role="status" aria-label="Loading" />;
}

const guarded = (el) => (
  <ErrorBoundary>
    <Suspense fallback={<PageFallback />}>{el}</Suspense>
  </ErrorBoundary>
);

/**
 * One game: rosters + props wherever the league has player markets (NFL, NBA,
 * NHL, MLB), game lines only otherwise (CFB, soccer). Chosen from the league's registry entry, not its name.
 */
function MatchupRoute() {
  const { league } = useParams();
  const { isGameLines, hasPlayers } = useLeagueMeta(league);
  return isGameLines && !hasPlayers ? <GameLinesPage /> : <MatchupPage />;
}

/** A permanent move: same query string and hash, history entry replaced. */
function KeepQueryRedirect({ to }) {
  const { search, hash } = useLocation();
  return <Navigate to={`${to}${search}${hash}`} replace />;
}

export default function App() {
  const { loading } = useAuth();
  // Opens on the user's last league, else whichever is in season - never a
  // hardcoded one. See utils/league.js.
  const [league, setLeagueState] = useState(initialLeague);
  const setLeague = useCallback((next) => {
    setLeagueState(next);
    rememberLeague(next);
  }, []);

  // A remembered league the server no longer serves (or never did) falls
  // back to one it does: the in-season default if that's listed, else the
  // first. Checked once the real list arrives, not against the fallback.
  const { leagues, loaded } = useLeagues();
  useEffect(() => {
    if (!loaded || leagues.some((l) => l.id === league)) return;
    const preferred = inSeasonLeague();
    const next = leagues.some((l) => l.id === preferred) ? preferred : leagues[0]?.id;
    if (next) setLeague(next);
  }, [loaded, leagues, league, setLeague]);

  if (loading) return <Splash />;

  return (
    <Router>
      <ScrollManager />
      <AppShell league={league} setLeague={setLeague}>
        <Routes>
          <Route path="/" element={guarded(<HomePage league={league} setLeague={setLeague} />)} />
          <Route path="/players" element={guarded(<PlayersPage league={league} />)} />
          <Route path="/players/:league/:id" element={guarded(<PlayerPage />)} />
          <Route path="/teams" element={guarded(<TeamsPage league={league} />)} />
          <Route path="/teams/:league/:id" element={guarded(<TeamPage />)} />
          <Route path="/discover" element={guarded(<DiscoverPage />)} />
          <Route path="/hot-cold" element={guarded(<HotColdPage />)} />
          <Route path="/about" element={guarded(<AboutPage />)} />
          <Route path="/terms" element={guarded(<TermsPage />)} />
          <Route path="/play-of-the-day" element={guarded(<PlayOfDayHistoryPage />)} />
          <Route path="/playbook" element={guarded(<PlaybookPage />)} />
          <Route path="/admin" element={<ProtectedRoute>{guarded(<AdminPage />)}</ProtectedRoute>} />
          <Route path="/privacy" element={guarded(<PrivacyPage />)} />
          <Route path="/responsible-gaming" element={guarded(<ResponsibleGamingPage />)} />
          <Route path="/me" element={<ProtectedRoute>{guarded(<MeRedirect />)}</ProtectedRoute>} />
          <Route path="/games" element={guarded(<MatchupsPage league={league} />)} />
          {/* Old paths kept so bookmarks and links still land somewhere real. */}
          <Route path="/matchups" element={<Navigate to="/games" replace />} />
          <Route path="/matchups/:league/:gameId" element={guarded(<MatchupRoute />)} />
          <Route path="/picks" element={guarded(<TopPicksPage />)} />
          <Route path="/top-picks" element={<Navigate to="/picks" replace />} />
          <Route path="/projections" element={guarded(<ProjectionPage league={league} />)} />
          <Route path="/past-weeks" element={guarded(<PastWeeksPage league={league} />)} />
          <Route path="/design" element={guarded(<DesignSystemPage />)} />
          <Route path="/my-picks" element={<ProtectedRoute>{guarded(<MyPicksPage />)}</ProtectedRoute>} />
          {/* 23a: old URLs keep working (bookmarks, shared links). */}
          <Route path="/history" element={<KeepQueryRedirect to="/my-picks" />} />
          <Route path="/bets" element={<KeepQueryRedirect to="/my-picks" />} />
          <Route path="/my-bets" element={<KeepQueryRedirect to="/my-picks" />} />
          <Route path="/community" element={<ProtectedRoute>{guarded(<CommunityPage />)}</ProtectedRoute>} />
          <Route path="/u/:username" element={<ProtectedRoute>{guarded(<ProfilePage />)}</ProtectedRoute>} />
          <Route path="/settings"
                 element={<ProtectedRoute>{guarded(<SettingsPage league={league} setLeague={setLeague} />)}</ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppShell>
    </Router>
  );
}
