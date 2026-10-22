// src/components/layout/AppShell.jsx
//
// The frame every screen sits in. docs/DESIGN-SYSTEM.md, "Layout".
//
//                 phone (<1024)              desktop (1024-1279)     wide (>=1280)
//   navigation    header + bottom tab bar    left sidebar            left sidebar
//   bet slip      bar above the tabs,        floating bar,           always-open right rail
//                 opens a sheet              opens a sheet           (DraftKings pattern)
//
// The slip is mounted HERE, once, so it's visible and submittable from every
// screen - it used to live inside the matchup page and vanish everywhere else.

import React, { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, ChevronUp, LogOut, MoreHorizontal, Settings, UserRound } from "lucide-react";

import Logo, { LogoMark, Wordmark } from "../brand/Logo.jsx";
import LeagueSwitch from "./LeagueSwitch.jsx";
import AuthModal from "../AuthModal.jsx";
import AgeGate from "../AgeGate.jsx";
import SiteFooter from "./SiteFooter.jsx";
import Modal from "../ui/Modal.jsx";
import Button from "../ui/Button.jsx";
import SlipPanel from "../slip/SlipPanel.jsx";
import { useSlipRail } from "../slip/useSlipRail.js";
import { useUserSettings } from "../../hooks/useUserSettings.js";
import { useExpectedHits } from "../slip/slipUtils.js";
import SlipProbe from "../slip/SlipProbe.jsx";
import { ABOUT_NAV, NAV, SETTINGS_NAV } from "../../design/icons.js";
import { useAuth } from "../../contexts/AuthContext.jsx";
import { useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

/** Whether a nav destination "owns" the current path. */
function isActive(to, pathname) {
  if (to === "/") return pathname === "/";
  if (to === "/me") return pathname.startsWith("/u/") || pathname === "/me";
  return pathname.startsWith(to);
}

// A sport's own screens: the sport tabs sit above these, so switching sport
// is one tap wherever you are inside a sport. Everywhere else is all-sport.
const SPORT_SCREENS = ["/games", "/picks", "/projections", "/matchups", "/past-weeks"];

function NavLink({ item, pathname, onClick }) {
  const { to, label, icon: Icon } = item;
  const active = isActive(to, pathname);
  return (
    <Link to={to} onClick={onClick} aria-current={active ? "page" : undefined}
          className={cn("flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                        active ? "bg-accent/10 text-accent-text" : "text-muted hover:bg-elevated hover:text-content")}>
      <Icon className="h-[1.125rem] w-[1.125rem] shrink-0" aria-hidden="true" />
      {label}
    </Link>
  );
}

function useNavItems() {
  const { isAuthenticated } = useAuth();
  return [...NAV, ...(isAuthenticated ? [SETTINGS_NAV] : []), ABOUT_NAV]
    .filter((i) => !i.protected || isAuthenticated);
}

function Sidebar({ onSignIn }) {
  const { pathname } = useLocation();
  const { isAuthenticated, user, logout } = useAuth();
  const items = useNavItems();

  return (
    <aside className="sticky top-0 hidden h-screen flex-col border-r border-line bg-canvas px-4 py-5 lg:flex">
      <Link to="/" className="mb-6 rounded-lg px-1" aria-label="Field Day home">
        <Logo size="md" />
      </Link>
      <nav aria-label="Main" className="space-y-0.5">
        {items.map((item) => <NavLink key={item.to} item={item} pathname={pathname} />)}
      </nav>
      <div className="mt-auto border-t border-line pt-4">
        {isAuthenticated ? (
          <div className="flex items-center gap-2 px-1">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-elevated text-muted">
              <UserRound className="h-4 w-4" aria-hidden="true" />
            </span>
            <p className="min-w-0 flex-1 truncate text-sm text-content">{user?.displayName || user?.email}</p>
            <button type="button" onClick={logout} aria-label="Sign out"
                    className="rounded-md p-1.5 text-subtle hover:bg-elevated hover:text-content">
              <LogOut className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        ) : (
          <Button className="w-full" onClick={onSignIn}>Sign in</Button>
        )}
      </div>
    </aside>
  );
}

function MobileHeader({ onSignIn }) {
  const { isAuthenticated } = useAuth();
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas/90 backdrop-blur lg:hidden">
      <div className="flex items-center justify-between gap-3 px-4 py-2.5">
        <Link to="/" className="flex items-center gap-2" aria-label="Field Day home">
          <LogoMark size={26} />
          <Wordmark size="sm" showTagline={false} />
        </Link>
        {isAuthenticated ? (
          <Link to={SETTINGS_NAV.to} aria-label="Account and settings"
                className="rounded-full p-1.5 text-muted hover:bg-elevated hover:text-content">
            <Settings className="h-5 w-5" aria-hidden="true" />
          </Link>
        ) : (
          <Button size="sm" onClick={onSignIn}>Sign in</Button>
        )}
      </div>
    </header>
  );
}

/** Phone: four tabs plus "More" for everything else. */
function TabBar() {
  const { pathname } = useLocation();
  const [more, setMore] = useState(false);
  const items = useNavItems();
  const tabs = items.filter((i) => i.tab);
  const rest = items.filter((i) => !i.tab);
  useEffect(() => setMore(false), [pathname]);
  const moreActive = rest.some((i) => isActive(i.to, pathname));
  return (
    <>
      <nav aria-label="Main"
           className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-canvas/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden">
        <ul className="grid" style={{ gridTemplateColumns: `repeat(${tabs.length + 1}, minmax(0, 1fr))` }}>
          {tabs.map(({ to, label, icon: Icon }) => {
            const active = isActive(to, pathname);
            return (
              <li key={to}>
                <Link to={to} aria-current={active ? "page" : undefined}
                      className={cn("flex flex-col items-center gap-0.5 py-2 text-[0.6875rem] font-medium",
                                    active ? "text-accent-text" : "text-subtle hover:text-content")}>
                  <Icon className="h-5 w-5" aria-hidden="true" />
                  {label}
                </Link>
              </li>
            );
          })}
          <li>
            <button type="button" onClick={() => setMore(true)} aria-haspopup="dialog"
                    className={cn("flex w-full flex-col items-center gap-0.5 py-2 text-[0.6875rem] font-medium",
                                  moreActive ? "text-accent-text" : "text-subtle hover:text-content")}>
              <MoreHorizontal className="h-5 w-5" aria-hidden="true" />
              More
            </button>
          </li>
        </ul>
      </nav>
      <Modal open={more} onClose={() => setMore(false)} title="More">
        <nav aria-label="More" className="space-y-0.5">
          {rest.map((item) => <NavLink key={item.to} item={item} pathname={pathname} />)}
        </nav>
      </Modal>
    </>
  );
}

/**
 * The sport tabs above a sport's own screens - the ONE sport selector there.
 * On Top Picks they lead with "All" (the default) and drive ?sport=, which
 * is what the page reads, so the highlighted tab always matches the list.
 * Choosing a sport there clears filters that belong to the previous one.
 */
function SportTabs({ league, setLeague }) {
  const { pathname } = useLocation();
  const [params, setParams] = useSearchParams();
  if (!SPORT_SCREENS.some((p) => pathname.startsWith(p)) || pathname.startsWith("/matchups/")) return null;
  const picks = pathname.startsWith("/picks");
  const current = picks ? params.get("sport") || "all" : league;
  const choose = (id) => {
    if (!picks) return setLeague(id);
    if (id !== "all") setLeague(id);
    const next = new URLSearchParams(params);
    ["game", "view", "pos", "market", "day"].forEach((k) => next.delete(k));
    if (id === "all") next.delete("sport"); else next.set("sport", id);
    setParams(next, { replace: true });
  };
  return (
    <div className="-mx-1 mb-4 flex items-center gap-1 overflow-x-auto px-1">
      {picks ? (
        <button type="button" role="radio" aria-checked={current === "all"} onClick={() => choose("all")}
                className={cn("shrink-0 rounded-lg border border-line px-3 py-1.5 text-xs font-semibold transition-colors",
                              current === "all" ? "bg-accent text-accent-fg" : "bg-surface text-muted hover:text-content")}>
          All
        </button>
      ) : null}
      <LeagueSwitch league={current === "all" ? null : current} setLeague={choose} compact inline className="w-max" />
    </div>
  );
}

/** Bar + sheet for screens narrower than the rail breakpoint. */
function SlipDock() {
  const slip = useBetSlip();
  const [open, setOpen] = useState(false);
  const [probs, report] = useExpectedHits();
  const { pathname } = useLocation();

  useEffect(() => setOpen(false), [pathname]);
  if (!slip.count && !open) return null;

  const known = slip.list.map((s) => probs[s.key]).filter((v) => v != null);
  const expected = known.reduce((a, v) => a + v / 100, 0);

  return (
    <>
      {/* Invisible: prices each row so the bar can show expected hits without
          opening the sheet. Same queries the panel uses, so they're shared. */}
      {slip.list.map((s) => <SlipProbe key={s.key} selection={s} onProbability={report} />)}
      {slip.count ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className={cn(
            "fixed z-40 flex items-center justify-between gap-3 rounded-card bg-accent px-4 py-3 text-accent-fg shadow-lg",
            "inset-x-3 bottom-[calc(4.25rem+env(safe-area-inset-bottom))]",
            "lg:inset-x-auto lg:bottom-6 lg:right-6 lg:w-80 xl:hidden"
          )}
        >
          <span className="tnum text-sm">
            <span className="font-semibold">{slip.count} {slip.count === 1 ? "pick" : "picks"}</span>
            {known.length ? <> · {expected.toFixed(1)} expected {expected.toFixed(1) === "1.0" ? "hit" : "hits"}</> : null}
          </span>
          <span className="inline-flex items-center gap-1 text-sm font-semibold">
            Review <ChevronUp className="h-4 w-4" aria-hidden="true" />
          </span>
        </button>
      ) : null}
      <Modal open={open} onClose={() => setOpen(false)} title={COPY.slip.title} bodyClassName="p-0"
             className="sm:max-w-lg">
        <SlipPanel onNavigate={() => setOpen(false)} />
      </Modal>
    </>
  );
}

const RAIL_COLUMNS = {
  hidden: "xl:grid-cols-[15rem_minmax(0,1fr)]",
  collapsed: "xl:grid-cols-[15rem_minmax(0,1fr)_3rem]",
  open: "xl:grid-cols-[15rem_minmax(0,1fr)_22rem]",
};

function SlipRail({ rail, count }) {
  if (rail.state === "hidden") return null;
  if (rail.state === "collapsed") {
    return (
      <aside aria-label={COPY.slip.collapsed} className="sticky top-0 hidden h-screen flex-col items-center border-l border-line bg-surface pt-5 xl:flex">
        <button type="button" onClick={rail.expand} aria-label={COPY.slip.open(count)}
                title={COPY.slip.open(count)}
                className="flex flex-col items-center gap-2 rounded-lg px-1.5 py-2 text-muted hover:bg-elevated hover:text-content">
          <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          <span className="tnum flex h-6 min-w-6 items-center justify-center rounded-full bg-accent px-1.5 text-xs font-bold text-accent-fg">{count}</span>
          <span className="text-2xs font-semibold uppercase tracking-wider [writing-mode:vertical-rl]">{COPY.slip.title}</span>
        </button>
      </aside>
    );
  }
  return (
    <aside aria-label={COPY.slip.title} className="sticky top-0 hidden h-screen flex-col border-l border-line bg-surface xl:flex">
      <button type="button" onClick={rail.collapse} aria-label={COPY.slip.collapse} title={COPY.slip.collapse}
              className="absolute -left-3 top-6 z-10 flex h-6 w-6 items-center justify-center rounded-full border border-line bg-surface text-muted shadow-sm hover:text-content">
        <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <SlipPanel className="h-full" />
    </aside>
  );
}

/** Visible whenever dev mode is on, so screenshots aren't mistaken for the regular view (23e). */
function DevModeBadge() {
  const { settings } = useUserSettings();
  if (!(settings.dev_mode && settings.can_use_dev_mode)) return null;
  return (
    <Link to="/settings" title="Dev mode is on - Settings > Developer"
          className="fixed right-3 top-3 z-50 rounded-full bg-warning px-2.5 py-1 text-2xs font-bold uppercase tracking-wider text-black shadow">
      Dev mode
    </Link>
  );
}

export default function AppShell({ league, setLeague, children }) {
  const [authOpen, setAuthOpen] = useState(false);
  const slip = useBetSlip();
  const rail = useSlipRail(slip.count);
  return (
    <div className={cn("min-h-screen bg-canvas text-content lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]", RAIL_COLUMNS[rail.state])}>
      <a href="#main-content"
         className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-accent focus:px-3 focus:py-2 focus:text-sm focus:text-accent-fg">
        Skip to content
      </a>
      <Sidebar onSignIn={() => setAuthOpen(true)} />
      <div className="min-w-0">
        <MobileHeader onSignIn={() => setAuthOpen(true)} />
        <main id="main-content" className="mx-auto w-full max-w-6xl px-4 pb-safe-nav pt-5 sm:px-6 lg:px-8 lg:pt-8">
          <SportTabs league={league} setLeague={setLeague} />
          {children}
          <SiteFooter />
        </main>
      </div>
      <SlipRail rail={rail} count={slip.count} />
      <TabBar />
      <SlipDock />
      <AuthModal open={authOpen} onClose={() => setAuthOpen(false)} />
      <AgeGate />
      <DevModeBadge />
    </div>
  );
}
