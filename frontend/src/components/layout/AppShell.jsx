// src/components/layout/AppShell.jsx
//
// The frame every screen sits in (DESIGN.md, "Navigation" and "Slip").
//
//                 phone (<1024)                 desktop (1024-1279)        wide (>=1280)
//   navigation    masthead + bottom tab bar     masthead with the tabs     masthead with the tabs
//   pick slip     bar above the tabs,           floating bar,              docked to the side
//                 opens a sheet                 opens a sheet
//
// The slip is mounted HERE, once, so it's visible and submittable from every
// screen.

import React, { useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, LogOut, MoreHorizontal, UserRound } from "lucide-react";

import Logo from "../brand/Logo.jsx";
import { SportChips } from "../filters/FilterBar.jsx";
import { useLeagues } from "../../hooks/useLeagues.js";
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
function isActive(item, pathname) {
  const owns = (to) => {
    if (to === "/") return pathname === "/";
    if (to === "/me") return pathname.startsWith("/u/") || pathname === "/me";
    return pathname.startsWith(to);
  };
  return owns(item.to) || (item.also ?? []).some(owns);
}

// A sport's own screens: the sport tabs sit above these, so switching sport
// is one tap wherever you are inside a sport. Everywhere else is all-sport.
const SPORT_SCREENS = ["/games", "/picks", "/projections", "/matchups", "/past-weeks"];

function useNavItems() {
  const { isAuthenticated } = useAuth();
  const items = [...NAV, ...(isAuthenticated ? [SETTINGS_NAV] : []), ABOUT_NAV]
    .filter((i) => !i.protected || isAuthenticated);
  return { tabs: items.filter((i) => i.tab), rest: items.filter((i) => !i.tab) };
}

/** A row in More: icon and label, the current page in Ink bold with a Rule Blue bar. */
function MoreLink({ item, pathname, onClick }) {
  const { to, label, icon: Icon } = item;
  const active = isActive(item, pathname);
  return (
    <Link to={to} onClick={onClick} aria-current={active ? "page" : undefined}
          className={cn("flex min-h-11 items-center gap-3 border-l-[3px] px-3 text-[0.9375rem]",
                        active ? "border-accent font-bold text-content" : "border-transparent font-medium text-muted hover:bg-elevated hover:text-content")}>
      <Icon className="h-[1.125rem] w-[1.125rem] shrink-0" strokeWidth={1.75} aria-hidden="true" />
      {label}
    </Link>
  );
}

function SignOut({ onDone }) {
  const { isAuthenticated, user, logout } = useAuth();
  if (!isAuthenticated) return null;
  return (
    <div className="mt-2 flex items-center gap-2 border-t border-line px-3 pt-3">
      <p className="min-w-0 flex-1 truncate text-sm text-muted">{user?.displayName || user?.email}</p>
      <button type="button" onClick={() => { onDone?.(); logout(); }}
              className="inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-accent-text hover:underline">
        <LogOut className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" /> Sign out
      </button>
    </div>
  );
}

/** Desktop: More opens a short list under the masthead. */
function MoreMenu({ items, tabs, pathname }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return undefined;
    const outside = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const escape = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);
  const active = items.some((i) => isActive(i, pathname)) && !tabs.some((i) => isActive(i, pathname));
  return (
    <div ref={ref} className="relative flex">
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
              className={cn("inline-flex items-center gap-1 border-b-[3px] text-[0.9375rem]",
                            active ? "border-accent font-bold text-content" : "border-transparent font-medium text-muted hover:text-content")}>
        {COPY.nav.more} <ChevronDown className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
      </button>
      {open ? (
        <div className="absolute left-0 top-full z-40 w-60 border border-line bg-surface py-2 shadow-overlay">
          <nav aria-label={COPY.nav.more}>
            {items.map((item) => <MoreLink key={item.to} item={item} pathname={pathname} />)}
          </nav>
          <SignOut onDone={() => setOpen(false)} />
        </div>
      ) : null}
    </div>
  );
}

/** The masthead on every screen: the mark, and on desktop the five tabs as text links. */
function Masthead({ onSignIn }) {
  const { pathname } = useLocation();
  const { isAuthenticated } = useAuth();
  const { tabs, rest } = useNavItems();
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas">
      <div className="mx-auto flex h-14 w-full max-w-[70rem] items-stretch gap-8 px-4 sm:px-6">
        <Link to="/" className="flex items-center" aria-label="Field Day home">
          <Logo size="sm" />
        </Link>
        <nav aria-label="Main" className="hidden items-stretch gap-6 lg:flex">
          {tabs.map((item) => {
            const active = isActive(item, pathname);
            return (
              <Link key={item.to} to={item.to} aria-current={active ? "page" : undefined}
                    className={cn("inline-flex items-center border-b-[3px] text-[0.9375rem]",
                                  active ? "border-accent font-bold text-content" : "border-transparent font-medium text-muted hover:text-content")}>
                {item.label}
              </Link>
            );
          })}
          <MoreMenu items={rest} tabs={tabs} pathname={pathname} />
        </nav>
        <div className="ml-auto flex items-center">
          {isAuthenticated ? (
            <Link to={SETTINGS_NAV.to} aria-label="Account and settings"
                  className="inline-flex h-11 w-11 items-center justify-center rounded text-muted hover:bg-elevated hover:text-content">
              <UserRound className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
            </Link>
          ) : (
            <Button size="sm" variant="secondary" onClick={onSignIn}>Sign in</Button>
          )}
        </div>
      </div>
    </header>
  );
}

/** Phone: the standard bottom tab bar, four tabs plus More. */
function TabBar() {
  const { pathname } = useLocation();
  const [more, setMore] = useState(false);
  const { tabs, rest } = useNavItems();
  useEffect(() => setMore(false), [pathname]);
  // A page a tab owns (Top plays is Today's) lights that tab only, not More too.
  const moreActive = rest.some((i) => isActive(i, pathname)) && !tabs.some((i) => isActive(i, pathname));
  const cell = (active) => cn("relative flex min-h-[3.25rem] w-full flex-col items-center justify-center gap-0.5 text-[0.6875rem]",
                              active ? "font-bold text-content" : "font-medium text-subtle hover:text-content");
  const bar = <span className="absolute inset-x-4 top-0 h-[3px] bg-accent" aria-hidden="true" />;
  return (
    <>
      <nav aria-label="Main"
           className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-canvas pb-[env(safe-area-inset-bottom)] lg:hidden">
        <ul className="grid" style={{ gridTemplateColumns: `repeat(${tabs.length + 1}, minmax(0, 1fr))` }}>
          {tabs.map((item) => {
            const active = isActive(item, pathname);
            const Icon = item.icon;
            return (
              <li key={item.to}>
                <Link to={item.to} aria-current={active ? "page" : undefined} className={cell(active)}>
                  {active ? bar : null}
                  <Icon className="h-5 w-5" strokeWidth={active ? 2.25 : 1.75} aria-hidden="true" />
                  {item.label}
                </Link>
              </li>
            );
          })}
          <li>
            <button type="button" onClick={() => setMore(true)} aria-haspopup="dialog" className={cell(moreActive)}>
              {moreActive ? bar : null}
              <MoreHorizontal className="h-5 w-5" strokeWidth={moreActive ? 2.25 : 1.75} aria-hidden="true" />
              {COPY.nav.more}
            </button>
          </li>
        </ul>
      </nav>
      <Modal open={more} onClose={() => setMore(false)} title={COPY.nav.more} bodyClassName="px-2 pb-4 pt-1">
        <nav aria-label={COPY.nav.more}>
          {rest.map((item) => <MoreLink key={item.to} item={item} pathname={pathname} />)}
        </nav>
        <SignOut onDone={() => setMore(false)} />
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
  const { leagues } = useLeagues();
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
  // The shared sport chips (26d): one look and behaviour on every screen.
  return (
    <div className="mb-4">
      <SportChips leagues={leagues} value={current} onChange={choose} allowAll={picks} />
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
            "fixed z-40 flex min-h-12 items-center justify-between gap-3 rounded bg-content px-4 py-3 text-canvas shadow-overlay",
            "inset-x-3 bottom-[calc(3.75rem+env(safe-area-inset-bottom))]",
            "lg:inset-x-auto lg:bottom-6 lg:right-6 lg:w-80 xl:hidden"
          )}
        >
          <span className="tnum flex gap-3 text-sm">
            <span className="font-semibold">{slip.count} {slip.count === 1 ? "pick" : "picks"}</span>
            {known.length ? <span>{expected.toFixed(1)} expected {expected.toFixed(1) === "1.0" ? "hit" : "hits"}</span> : null}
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
  hidden: "",
  collapsed: "xl:grid xl:grid-cols-[minmax(0,1fr)_3rem]",
  open: "xl:grid xl:grid-cols-[minmax(0,1fr)_22rem]",
};

function SlipRail({ rail, count }) {
  if (rail.state === "hidden") return null;
  if (rail.state === "collapsed") {
    return (
      <aside aria-label={COPY.slip.collapsed} className="sticky top-14 hidden h-[calc(100vh-3.5rem)] flex-col items-center border-l border-line bg-surface pt-5 xl:flex">
        <button type="button" onClick={rail.expand} aria-label={COPY.slip.open(count)}
                title={COPY.slip.open(count)}
                className="flex flex-col items-center gap-2 rounded px-1.5 py-2 text-muted hover:bg-elevated hover:text-content">
          <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          <span className="tnum flex h-6 min-w-6 items-center justify-center rounded-sm bg-content px-1.5 font-mono text-xs font-semibold text-canvas">{count}</span>
          <span className="text-xs font-semibold [writing-mode:vertical-rl]">{COPY.slip.title}</span>
        </button>
      </aside>
    );
  }
  return (
    <aside aria-label={COPY.slip.title} className="sticky top-14 hidden h-[calc(100vh-3.5rem)] flex-col border-l border-line bg-surface xl:flex">
      <button type="button" onClick={rail.collapse} aria-label={COPY.slip.collapse} title={COPY.slip.collapse}
              className="absolute -left-3 top-6 z-10 flex h-6 w-6 items-center justify-center rounded border border-line bg-surface text-muted hover:text-content">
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
          className="fixed bottom-20 right-3 z-50 rounded bg-warning px-2.5 py-1 text-xs font-bold text-canvas lg:bottom-3">
      Dev mode
    </Link>
  );
}

export default function AppShell({ league, setLeague, children }) {
  const [authOpen, setAuthOpen] = useState(false);
  const slip = useBetSlip();
  const rail = useSlipRail(slip.count);
  return (
    <div className="min-h-screen bg-canvas text-content">
      <a href="#main-content"
         className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-content focus:px-3 focus:py-2 focus:text-sm focus:text-canvas">
        Skip to content
      </a>
      <Masthead onSignIn={() => setAuthOpen(true)} />
      <div className={RAIL_COLUMNS[rail.state]}>
        <main id="main-content" className="mx-auto w-full min-w-0 max-w-[70rem] px-4 pb-safe-nav pt-4 sm:px-6 lg:pt-8">
          <SportTabs league={league} setLeague={setLeague} />
          {/* Holds the footer below the fold while a page loads, so it doesn't
              jump down when the content arrives (a layout shift on every visit). */}
          <div className="min-h-[70vh]">{children}</div>
          <SiteFooter />
        </main>
        <SlipRail rail={rail} count={slip.count} />
      </div>
      <TabBar />
      <SlipDock />
      <AuthModal open={authOpen} onClose={() => setAuthOpen(false)} />
      <AgeGate />
      <DevModeBadge />
    </div>
  );
}
