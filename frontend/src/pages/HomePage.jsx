// src/pages/HomePage.jsx
//
// The landing screen (item 19): pick a sport, every sport's upcoming games,
// the current sport's top picks, the discovery boards, and your bets. Each
// section loads on its own (skeletons; a slow aggregate never blocks the
// page) and a board with nothing real to show is hidden, not shown empty.
//
//   phone     one column: your bets, a swipeable strip of picks, the games
//   desktop   hero across the top; your bets beside a 2x3 grid of picks;
//             the week's games in two columns underneath
//
// Every block uses the shared components (PickCard, GameRow, StatusBadge...)
// so Home is a summary of the other screens, not a fourth way of drawing them.

import React, { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import GameRow from "../components/data/GameRow.jsx";
import PickCard from "../components/data/PickCard.jsx";
import PlayerAvatar from "../components/data/PlayerAvatar.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import DirectionTag from "../components/data/DirectionTag.jsx";
import StatusBadge from "../components/data/StatusBadge.jsx";
import { useTopPicks } from "../hooks/useSchedule.js";
import { useLeagueMeta, useLeagues } from "../hooks/useLeagues.js";
import { usePopular, usePublicUsers, useTrends, useUpcomingAll } from "../hooks/useHub.js";
import SportIcon from "../components/brand/SportIcon.jsx";
import { PopularItem, PublicUserCard, TrendItem } from "../components/discover/Boards.jsx";
import { useBets } from "../hooks/useBets.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { marketLabel } from "../design/icons.js";
import { formatDay } from "../utils/games.js";
import { cn } from "../utils/cn.js";

function SectionHeader({ title, to, linkLabel }) {
  return (
    <div className="mb-3 flex items-end justify-between gap-3">
      <h2 className="type-section">{title}</h2>
      {to ? (
        <Link to={to} className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
          {linkLabel}
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      ) : null}
    </div>
  );
}

/** Record, and - once any settled bet carries a snapshot - the model check. */
function YourBets({ bets, isLoading }) {
  const stats = useMemo(() => {
    const list = bets ?? [];
    const won = list.filter((b) => b.status === "WON").length;
    const lost = list.filter((b) => b.status === "LOST").length;
    const push = list.filter((b) => b.status === "PUSH").length;
    const open = list.filter((b) => b.status === "PENDING");
    const judged = list.filter((b) => (b.status === "WON" || b.status === "LOST") && b.model_p_hit != null);
    const modelAvg = judged.length ? judged.reduce((a, b) => a + b.model_p_hit, 0) / judged.length : null;
    const actual = judged.length ? (judged.filter((b) => b.status === "WON").length / judged.length) * 100 : null;
    return { won, lost, push, open, judged: judged.length, modelAvg, actual };
  }, [bets]);

  if (isLoading) return <div className="skeleton h-40 rounded-card" />;

  return (
    <Card className="p-4">
      <div className="flex items-baseline justify-between gap-3">
        <p className="type-stat-lg text-content">
          {stats.won}–{stats.lost}
          {stats.push ? <span className="text-subtle">–{stats.push}</span> : null}
        </p>
        <p className="type-meta">{stats.open.length} open</p>
      </div>
      {stats.modelAvg != null ? (
        <p className="tnum mt-1 text-xs text-muted">
          We gave these {Math.round(stats.modelAvg)}% · they hit {Math.round(stats.actual)}%
          <span className="text-subtle"> ({stats.judged} settled)</span>
        </p>
      ) : (
        <p className="mt-1 text-xs text-subtle">Settled bets show up here.</p>
      )}

      {stats.open.length ? (
        <ul className="mt-3 space-y-2.5 border-t border-line pt-3">
          {stats.open.slice(0, 3).map((b) => (
            <li key={b.id} className="flex items-center gap-2.5">
              {b.player_name ? (
                <PlayerAvatar name={b.player_name} headshotUrl={b.headshot_url} teamColor={b.team_brand?.color} size="sm" />
              ) : (
                <TeamBadge brand={b.team_brand} size="sm" />
              )}
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-content">{b.player_name || b.team_name}</p>
                <p className="truncate text-2xs text-subtle">
                  {marketLabel(b.prop_type)}{b.game_date ? ` · ${formatDay(b.game_date)}` : ""}
                </p>
              </div>
              <DirectionTag direction={b.direction} line={b.line} />
            </li>
          ))}
        </ul>
      ) : null}
      <p className="mt-3 text-2xs text-subtle">Bets settle on their own the morning after each game.</p>
      <Link to="/history" className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        All bets <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
      </Link>
    </Card>
  );
}

function SignedOutBets() {
  return (
    <Card className="p-4">
      <StatusBadge status="PENDING" />
      <p className="type-title mt-3">Track your bets</p>
      <p className="type-body mt-1">
        Sign in to track your picks. They settle automatically after each game.
      </p>
    </Card>
  );
}

/** Sport tiles from the server's league registry - one entry adds a tile. */
function SportPicker({ league, setLeague }) {
  const { leagues } = useLeagues();
  const navigate = useNavigate();
  return (
    <div className="grid grid-cols-3 gap-2 sm:grid-cols-5 lg:grid-cols-6">
      {leagues.map((l) => (
        <button key={l.id} type="button" onClick={() => { setLeague(l.id); navigate("/games"); }}
                className={cn("flex flex-col items-center gap-1.5 rounded-card border px-2 py-3 text-sm font-semibold transition-colors",
                              league === l.id ? "border-accent bg-accent/10 text-accent-text"
                                : "border-line bg-surface text-content hover:border-line-strong")}>
          <SportIcon sport={l.sport} league={l.id} size={22} title="" />
          <span className="truncate">{l.short_name}</span>
        </button>
      ))}
    </div>
  );
}

/** Upcoming games across every sport, filterable by sport. */
function UpcomingAll() {
  const q = useUpcomingAll();
  const [only, setOnly] = useState(null);
  const { leagues } = useLeagues();
  const names = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  if (q.isLoading) return <div className="skeleton h-64 rounded-card" />;
  const games = q.data?.games ?? [];
  if (!games.length) return <EmptyCard text="No games scheduled in the next week." />;
  const shown = games.filter((g) => !only || g.league === only).slice(0, 16);
  return (
    <div className="space-y-3">
      <div className="-mx-1 flex gap-1.5 overflow-x-auto px-1" role="group" aria-label="Filter by sport">
        {[null, ...(q.data?.leagues ?? [])].map((id) => (
          <button key={id || "all"} type="button" aria-pressed={only === id} onClick={() => setOnly(id)}
                  className={cn("inline-flex shrink-0 items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold",
                                only === id ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content")}>
            {id ? <SportIcon league={id} size={12} title="" /> : null}
            {id ? names[id] ?? id.toUpperCase() : "All sports"}
          </button>
        ))}
      </div>
      <Card className="overflow-hidden">
        <ul className="grid divide-y divide-line lg:grid-cols-2 lg:divide-y-0">
          {shown.map((g, i) => (
            <li key={`${g.league}-${g.game_id}`}
                className={cn("lg:border-line", i >= 2 && "lg:border-t", i % 2 === 0 && "lg:border-r")}>
              <div className="flex items-center gap-1 pl-3">
                <SportIcon league={g.league} size={12} title={names[g.league]} className="shrink-0 text-subtle" />
                <GameRow game={g} league={g.league} withDate className="min-w-0 flex-1 pl-1" />
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function EmptyCard({ text }) {
  return <Card className="p-4"><p className="type-body">{text}</p></Card>;
}

/** Hidden until it has something real to show - never an empty board. */
function Section({ title, to, linkLabel, children }) {
  return (
    <section className="min-w-0">
      <SectionHeader title={title} to={to} linkLabel={linkLabel} />
      {children}
    </section>
  );
}

function TrendsPreview() {
  const q = useTrends("nfl");
  if (q.isLoading) return <Section title="Hot & cold"><div className="skeleton h-40 rounded-card" /></Section>;
  const items = q.data?.items ?? [];
  if (!items.length) return null;
  return (
    <Section title="Hot & cold" to="/discover" linkLabel="All trends">
      <Card className="overflow-hidden">
        <ul className="divide-y divide-line">{items.slice(0, 4).map((t) => <TrendItem key={`${t.player_id}-${t.market}`} t={t} />)}</ul>
        <p className="border-t border-line px-4 py-2 text-2xs text-subtle">Last 10 vs today's line. Trends, not picks - streaks regress.</p>
      </Card>
    </Section>
  );
}

function PopularPreview() {
  const q = usePopular("week");
  const items = q.data?.items ?? [];
  if (q.isLoading || !items.length) return null;
  return (
    <Section title="Popular picks" to="/discover?tab=popular" linkLabel="See all">
      <Card className="overflow-hidden">
        <ul className="divide-y divide-line">{items.slice(0, 4).map((p, i) => <PopularItem key={i} p={p} />)}</ul>
      </Card>
    </Section>
  );
}

function UsersPreview() {
  const q = usePublicUsers("week");
  const users = q.data?.users ?? [];
  if (q.isLoading || !users.length) return null;
  return (
    <Section title="Hot bettors" to="/discover?tab=users" linkLabel="See all">
      <div className="space-y-2">{users.slice(0, 3).map((u) => <PublicUserCard key={u.username} u={u} compact />)}</div>
    </Section>
  );
}

export default function HomePage({ league, setLeague }) {
  const { isAuthenticated } = useAuth();
  // Same query key as the Picks screen (limit 25), so the two share one
  // cached request; Home just shows the top six.
  const picks = useTopPicks(league);
  const meta = useLeagueMeta(league);
  const bets = useBets();
  const topSix = (picks.data ?? []).slice(0, 6);

  return (
    <div className="space-y-8">
      <section>
        <p className="type-overline">Field Day</p>
        <h1 className="type-hero mt-1">Pick a sport</h1>
        <div className="mt-3"><SportPicker league={league} setLeague={setLeague} /></div>
      </section>

      <div className="grid gap-8 lg:grid-cols-3">
        <section className="lg:order-2">
          <SectionHeader title="Your bets" />
          {isAuthenticated ? <YourBets bets={bets.data} isLoading={bets.isLoading} /> : <SignedOutBets />}
        </section>
        <section className="min-w-0 lg:order-1 lg:col-span-2">
          <SectionHeader title="Upcoming games" />
          <UpcomingAll />
        </section>
      </div>

      {meta.hasPlayers && (picks.isLoading || topSix.length) ? (
        <Section title={`Top picks · ${meta.short_name}`} to="/picks" linkLabel="See all">
          {picks.isLoading ? (
            <div className="skeleton h-48 rounded-card" />
          ) : (
            <div className={cn("-mx-4 flex snap-x snap-mandatory gap-3 overflow-x-auto px-4 pb-1",
                               "sm:mx-0 sm:grid sm:grid-cols-2 sm:overflow-visible sm:px-0 2xl:grid-cols-3")}>
              {topSix.map((p) => (
                <PickCard key={`${p.game_id}-${p.player_id}-${p.prop}`} pick={p}
                          className="w-[15.5rem] shrink-0 snap-start sm:w-auto" />
              ))}
            </div>
          )}
        </Section>
      ) : null}

      <div className="grid gap-8 lg:grid-cols-2">
        <TrendsPreview />
        <PopularPreview />
        <UsersPreview />
      </div>
    </div>
  );
}
