// src/pages/DiscoverPage.jsx - Discover (DESIGN.md, "Pages"): Popular Picks and
// the Leaderboard. Hot & Cold has its own tab (/hot-cold); an old ?tab=trends
// link goes there, and ?tab=users (Top Pickers) opens the Leaderboard.

import React, { useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";

import Button from "../components/ui/Button.jsx";
import AuthModal from "../components/AuthModal.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import { Segmented } from "../components/filters/FilterBar.jsx";
import { chipClass } from "../components/filters/chip.js";
import { LeaderRow, PopularItem, PublicUserCard } from "../components/discover/Boards.jsx";
import { usePopular, usePublicUsers } from "../hooks/useHub.js";
import { useLeaderboard } from "../hooks/useSocial.js";
import { useLeagues } from "../hooks/useLeagues.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { COPY } from "../copy/index.js";

const D = COPY.discover;
const TABS = [["popular", D.popular], ["leaderboard", D.leaderboard]];
const pct = (v) => (v == null ? "—" : `${v}%`);

function Rows({ n = 5 }) {
  return (
    <ul className="divide-y divide-line" aria-hidden="true">
      {Array.from({ length: n }, (_, i) => <li key={i} className="py-3"><div className="skeleton h-7" /></li>)}
    </ul>
  );
}

function Popular() {
  const [window, setWindow] = useState("week");
  const q = usePopular(window);
  const { leagues } = useLeagues();
  const names = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  const items = q.data?.items ?? [];
  return (
    <section aria-label={D.popular} className="space-y-3">
      <p className="type-body text-sm">{D.popularAbout(q.data?.min_users ?? 3)}</p>
      <Segmented label="Window" value={window} onChange={setWindow} options={[["day", D.windows.day], ["week", D.windows.week]]} />
      {q.isLoading ? <Rows /> : items.length ? (
        <ul className="divide-y divide-line border-y-[1.5px] border-b-line border-t-line-strong">
          {items.map((p, i) => <PopularItem key={i} p={p} leagueName={names[p.league]} />)}
        </ul>
      ) : <p className="type-body border-t-[1.5px] border-line-strong py-4 text-sm">{D.popularNone}</p>}
    </section>
  );
}

function SignInFirst() {
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-3 border-t-[1.5px] border-line-strong py-4">
      <div>
        <p className="type-row">{D.usersSignIn}</p>
        <p className="type-body mt-1 text-sm">{D.usersSignInHint}</p>
      </div>
      <Button onClick={() => setOpen(true)}>{COPY.auth.signIn}</Button>
      <AuthModal open={open} onClose={() => setOpen(false)} />
    </div>
  );
}

function Leaderboard() {
  const { isAuthenticated } = useAuth();
  const [window, setWindow] = useState("week");
  const boards = useLeaderboard();
  const users = usePublicUsers(window);
  if (!isAuthenticated) return <SignInFirst />;
  const b = boards.data;
  const list = users.data?.users ?? [];
  return (
    <div className="space-y-10">
      <div className="grid gap-x-10 gap-y-8 lg:grid-cols-2">
        <section aria-labelledby="week-leaders" className="min-w-0">
          <SectionHead id="week-leaders" title={D.weekLeaders} note={b ? D.weekNote(b.min_slips) : null} />
          {boards.isLoading ? <Rows /> : b?.weekly?.length ? (
            <ol className="divide-y divide-line border-b border-line">
              {b.weekly.map((r, i) => (
                <LeaderRow key={r.username} rank={i + 1} username={r.username} avatarUrl={r.avatar_url} right={pct(r.win_rate)} sub={`${r.won}-${r.lost}`} />
              ))}
            </ol>
          ) : <p className="type-body py-3 text-sm">{D.weekNone}</p>}
        </section>
        <section aria-labelledby="on-fire" className="min-w-0">
          <SectionHead id="on-fire" title={D.onFire} note={b ? D.fireNote(b.min_streak) : null} />
          {boards.isLoading ? <Rows /> : b?.hot?.length ? (
            <ol className="divide-y divide-line border-b border-line">
              {b.hot.map((r, i) => (
                <LeaderRow key={r.username} rank={i + 1} username={r.username} avatarUrl={r.avatar_url} right={`W${r.streak}`} sub={`${pct(r.win_rate)} overall`} />
              ))}
            </ol>
          ) : <p className="type-body py-3 text-sm">{D.fireNone}</p>}
        </section>
      </div>

      <section aria-labelledby="top-pickers" className="space-y-3">
        <SectionHead id="top-pickers" title={D.users} />
        <p className="type-body text-sm">{D.usersAbout(users.data?.min_slips ?? 10)} {users.data?.disclaimer}</p>
        <Segmented label="Window" value={window} onChange={setWindow} options={[["week", D.windows.week], ["month", D.windows.month]]} />
        {users.isLoading ? <Rows /> : list.length ? (
          <div className="space-y-6">{list.map((u) => <PublicUserCard key={u.username} u={u} />)}</div>
        ) : (
          <div className="py-2">
            <p className="type-row">{D.usersNone}</p>
            <p className="type-body mt-1 text-sm">{D.usersNoneHint}</p>
          </div>
        )}
      </section>
    </div>
  );
}

export default function DiscoverPage() {
  const [params, setParams] = useSearchParams();
  if (params.get("tab") === "trends") return <Navigate to="/hot-cold" replace />;
  const asked = params.get("tab") === "users" ? "leaderboard" : params.get("tab");
  const tab = TABS.some(([k]) => k === asked) ? asked : "popular";
  return (
    <div className="space-y-6">
      <PageHeader title={D.title} subtitle={D.subtitle} className="!mb-0" />
      <div role="tablist" className="flex gap-4 border-b border-line">
        {TABS.map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setParams({ tab: k }, { replace: true })}
                  className={chipClass(tab === k)}>
            {l}
          </button>
        ))}
      </div>
      {tab === "popular" ? <div className="max-w-3xl"><Popular /></div> : <Leaderboard />}
    </div>
  );
}
