// src/components/Sidebar.jsx
import React, { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { CalendarDays, ClipboardList, Settings, TrendingUp, X } from "lucide-react";
import { useAuth } from "../contexts/AuthContext.jsx";
import { cn } from "../utils/cn.js";

const LEAGUES = [
  { id: "nba", label: "NBA" },
  { id: "nfl", label: "NFL" },
];

// Projections is no longer a tab. Browsing a matchup and reading a projection
// were two halves of one job, and splitting them across tabs meant re-entering
// the player and opponent by hand to finish it - the projection view now opens
// over the matchup screen instead.
//
// The route survives (linked from the matchups screen) because it's the only
// way to reach a player who isn't in a scheduled game: a bye week, a fixture
// outside the window, or a hypothetical matchup.
const NAV = [
  { to: "/", label: "Matchups", icon: CalendarDays, protected: false },
  { to: "/top-picks", label: "Top Picks", icon: TrendingUp, protected: false },
  { to: "/history", label: "Bet History", icon: ClipboardList, protected: true },
  { to: "/settings", label: "Settings", icon: Settings, protected: true },
];

function SidebarContent({ league, setLeague, onNavigate }) {
  const location = useLocation();
  const { isAuthenticated, user } = useAuth();

  return (
    <div className="flex h-full flex-col justify-between p-4">
      <div>
        <div className="mb-7 flex items-center gap-2 px-2">
          <span className="flex h-6 w-6 items-center justify-center rounded-md bg-accent text-xs font-bold text-accent-fg">
            F
          </span>
          <span className="text-sm font-semibold tracking-tight text-content">Field Day</span>
        </div>

        {/* League switcher - a segmented control rather than two nav buttons,
            since it filters content rather than navigating anywhere. */}
        <div
          role="radiogroup"
          aria-label="League"
          className="mb-6 flex gap-0.5 rounded-lg border border-line bg-surface p-0.5"
        >
          {LEAGUES.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={league === id}
              onClick={() => setLeague(id)}
              className={cn(
                "flex-1 rounded-md py-1.5 text-sm font-medium transition-colors",
                league === id
                  ? "bg-accent text-accent-fg"
                  : "text-muted hover:bg-elevated hover:text-content"
              )}
            >
              {label}
            </button>
          ))}
        </div>

        <nav className="space-y-0.5" aria-label="Main">
          {NAV.filter((item) => !item.protected || isAuthenticated).map(({ to, label, icon: Icon }) => {
            // "/" also owns the /matchups/* subtree, so the nav item stays lit
            // while the user is deep in a matchup rather than showing nothing
            // selected.
            const active =
              location.pathname === to ||
              (to === "/" && location.pathname.startsWith("/matchups"));
            return (
              <Link
                key={to}
                to={to}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors",
                  active
                    ? "bg-accent/12 text-accent-text"
                    : "text-muted hover:bg-elevated hover:text-content"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {label}
              </Link>
            );
          })}
        </nav>
      </div>

      {isAuthenticated && user ? (
        <div className="border-t border-line px-2.5 pt-3">
          <p className="truncate text-sm font-medium text-content">
            {user.displayName || user.email}
          </p>
          <p className="truncate text-xs text-subtle">Signed in</p>
        </div>
      ) : null}
    </div>
  );
}

export default function Sidebar({ league, setLeague, mobileOpen, onCloseMobile }) {
  // Close the drawer on Escape, matching the modal's behaviour.
  useEffect(() => {
    if (!mobileOpen) return undefined;
    const onKey = (e) => e.key === "Escape" && onCloseMobile();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [mobileOpen, onCloseMobile]);

  return (
    <>
      {/* Desktop: persistent rail */}
      <aside className="hidden w-56 shrink-0 border-r border-line bg-canvas lg:block">
        <div className="sticky top-0 h-screen">
          <SidebarContent league={league} setLeague={setLeague} />
        </div>
      </aside>

      {/* Mobile: overlay drawer */}
      {mobileOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Close navigation"
            onClick={onCloseMobile}
            className="absolute inset-0 h-full w-full cursor-default bg-black/60 backdrop-blur-sm"
          />
          <div className="absolute inset-y-0 left-0 w-64 animate-fade-in border-r border-line bg-canvas">
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation"
              className="absolute right-3 top-3 rounded-lg p-1.5 text-subtle hover:bg-elevated hover:text-content"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
            <SidebarContent league={league} setLeague={setLeague} onNavigate={onCloseMobile} />
          </div>
        </div>
      ) : null}
    </>
  );
}
