// src/pages/DiscoverPage.jsx - the discovery boards in full (item 20):
// hot & cold trends, popular picks, and public bettors' recent plays.

import React, { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Sparkles } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { PopularItem, PublicUserCard, TrendItem } from "../components/discover/Boards.jsx";
import { usePopular, usePublicUsers, useTrends } from "../hooks/useHub.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { marketLabel } from "../design/icons.js";
import { cn } from "../utils/cn.js";
import { COPY } from "../copy/index.js";

const TABS = [["trends", "Hot & cold"], ["popular", "Popular picks"], ["users", COPY.discover.users]];

function Chips({ value, onChange, options, label }) {
  return (
    <div className="flex flex-wrap gap-1" role="group" aria-label={label}>
      {options.map(([v, l]) => (
        <button key={v || "all"} type="button" aria-pressed={value === v} onClick={() => onChange(v)}
                className={cn("rounded-full border px-3 py-1 text-xs font-semibold",
                              value === v ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content")}>
          {l}
        </button>
      ))}
    </div>
  );
}

function Trends() {
  const q = useTrends("all");
  const [league, setLeague] = useState("");
  const [side, setSide] = useState("");
  const [stat, setStat] = useState("");
  const [minGames, setMinGames] = useState(8);
  const items = q.data?.items ?? [];
  const stats = [...new Set(items.filter((t) => !league || t.league === league).map((t) => t.market))];
  const shown = items.filter((t) => (!league || t.league === league) && (!side || t.side === side)
    && (!stat || t.market === stat) && t.games >= minGames);
  const leaguesWith = q.data?.leagues ?? [];
  if (q.isLoading) return <div className="skeleton h-72 rounded-card" />;
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">{q.data?.definition} These are trends, not picks: lines are set near 50/50,
        so extreme records are partly luck and tend to even out. A 9/10 is not a lock.</p>
      <div className="flex flex-wrap items-center gap-3">
        {leaguesWith.length > 1 ? (
          <Chips label="Sport" value={league} onChange={(v) => { setLeague(v); setStat(""); }}
                 options={[["", "All sports"], ...leaguesWith.map((l) => [l, l.toUpperCase()])]} />
        ) : null}
        <Chips label="Side" value={side} onChange={setSide} options={[["", "Hot & cold"], ["OVER", "Overs"], ["UNDER", "Unders"]]} />
        <select aria-label="Stat" value={stat} onChange={(e) => setStat(e.target.value)}
                className="rounded-md border border-line bg-canvas px-2 py-1 text-xs text-content">
          <option value="">All stats</option>
          {stats.map((s) => <option key={s} value={s}>{marketLabel(s)}</option>)}
        </select>
        <label className="flex items-center gap-1 text-xs text-muted">Min games
          <select value={minGames} onChange={(e) => setMinGames(Number(e.target.value))}
                  className="rounded-md border border-line bg-canvas px-2 py-1 text-xs text-content">
            {[6, 8, 10].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
      </div>
      {shown.length ? (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-line">{shown.map((t) => <TrendItem key={`${t.player_id}-${t.market}`} t={t} />)}</ul>
        </Card>
      ) : <Card><EmptyState icon={Sparkles} title="No trends right now" description={q.data?.note || "Nothing extreme against today's lines."} /></Card>}
    </div>
  );
}

function Popular() {
  const [window, setWindow] = useState("week");
  const q = usePopular(window);
  const items = q.data?.items ?? [];
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">What public users are picking, counted only when at least {q.data?.min_users ?? 3} different
        people made the pick. Picks lock at kickoff. Popular isn't the same as good - the model's number sits beside each.</p>
      <Chips label="Window" value={window} onChange={setWindow} options={[["day", "Today"], ["week", "This week"]]} />
      {q.isLoading ? <div className="skeleton h-48 rounded-card" /> : items.length ? (
        <Card className="overflow-hidden"><ul className="divide-y divide-line">{items.map((p, i) => <PopularItem key={i} p={p} />)}</ul></Card>
      ) : <Card><EmptyState icon={Sparkles} title="Not enough picks yet" description="This fills in as more people share their picks publicly." /></Card>}
    </div>
  );
}

function Bettors() {
  const { isAuthenticated } = useAuth();
  const [window, setWindow] = useState("week");
  const q = usePublicUsers(window);
  if (!isAuthenticated) return <Card><EmptyState icon={Sparkles} title={COPY.discover.usersSignIn} description="Public profiles are visible to signed-in users." /></Card>;
  const users = q.data?.users ?? [];
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">
        Public profiles with at least {q.data?.min_slips ?? 10} decided slips, ranked on automatically settled results only.
        "Picks averaged" is the model's chance for their slips: winning a lot on easy picks isn't the same as beating
        expectation. {q.data?.disclaimer}
      </p>
      <Chips label="Window" value={window} onChange={setWindow} options={[["week", "This week"], ["month", "30 days"]]} />
      {q.isLoading ? <div className="skeleton h-48 rounded-card" /> : users.length ? (
        <div className="space-y-3">{users.map((u) => <PublicUserCard key={u.username} u={u} />)}</div>
      ) : <Card><EmptyState icon={Sparkles} title={COPY.discover.usersNone} description="Boards appear once enough public slips have settled." /></Card>}
    </div>
  );
}

export default function DiscoverPage() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.some(([k]) => k === params.get("tab")) ? params.get("tab") : "trends";
  return (
    <div className="space-y-4">
      <PageHeader title="Discover" subtitle="Who's hot, what people are picking, and who's been right." />
      <div role="tablist" className="inline-flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
        {TABS.map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setParams({ tab: k }, { replace: true })}
                  className={cn("rounded-md px-3 py-1.5 text-sm font-semibold", tab === k ? "bg-elevated text-content" : "text-subtle hover:text-content")}>
            {l}
          </button>
        ))}
      </div>
      {tab === "trends" ? <Trends /> : tab === "popular" ? <Popular /> : <Bettors />}
    </div>
  );
}
