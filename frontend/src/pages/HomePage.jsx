// src/pages/HomePage.jsx
//
// The landing tab: what's on this week, what the model likes, and where your
// bets stand - each a way into the deeper screens.
//
//   phone     one column: your bets, a swipeable strip of picks, the games
//   desktop   hero across the top; your bets beside a 2x3 grid of picks;
//             the week's games in two columns underneath
//
// Every block uses the shared components (PickCard, GameRow, StatusBadge...)
// so Home is a summary of the other screens, not a fourth way of drawing them.

import React, { useMemo } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, TrendingUp } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import GameRow from "../components/data/GameRow.jsx";
import PickCard from "../components/data/PickCard.jsx";
import PlayerAvatar from "../components/data/PlayerAvatar.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import DirectionTag from "../components/data/DirectionTag.jsx";
import StatusBadge from "../components/data/StatusBadge.jsx";
import { useSchedule, useTopPicks } from "../hooks/useSchedule.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import SlateBoard from "../components/data/SlateBoard.jsx";
import { useBets } from "../hooks/useBets.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { marketLabel } from "../design/icons.js";
import { formatDay, slateLabel, isFarSlate, daysUntil } from "../utils/games.js";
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
          Model said {Math.round(stats.modelAvg)}% on these · they hit {Math.round(stats.actual)}%
          <span className="text-subtle"> ({stats.judged} settled)</span>
        </p>
      ) : (
        <p className="mt-1 text-xs text-subtle">Settled bets appear here with what the model said at the time.</p>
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
        Sign in to track picks. They settle themselves after the game, next to what the model said when you made them.
      </p>
    </Card>
  );
}

export default function HomePage({ league }) {
  const { isAuthenticated } = useAuth();
  const schedule = useSchedule(league);
  // Same query key as the Picks screen (limit 25), so the two share one
  // cached request; Home just shows the top six.
  const picks = useTopPicks(league);
  const meta = useLeagueMeta(league);
  const bets = useBets();

  const games = schedule.data ?? [];
  const upcoming = games.filter((g) => !g.is_final);
  const slate = slateLabel(upcoming.length ? upcoming : games, league);
  const far = isFarSlate(games);
  const inDays = far ? daysUntil(upcoming[0].game_date) : null;
  const topSix = (picks.data ?? []).slice(0, 6);

  return (
    <div className="space-y-8">
      {/* Hero */}
      <section>
        <p className="type-overline">{meta.short_name} · {far ? "up next" : "this week"}</p>
        <h1 className="type-hero mt-1">{schedule.isLoading ? " " : slate || "No games scheduled"}</h1>
        <p className="type-meta mt-1">
          {schedule.isLoading
            ? " "
            : far
              ? `Nothing this week - next games in ${inDays} days`
              : upcoming.length
              ? `${upcoming.length} ${upcoming.length === 1 ? "game" : "games"} ahead`
              : games.length
                ? "Most recent completed slate"
                : "Check back when the schedule is out"}
        </p>
      </section>

      <div className="grid gap-8 lg:grid-cols-3">
        {/* Your bets: first on a phone (it's the most personal), a side column on desktop */}
        <section className="lg:order-2">
          <SectionHeader title="Your bets" />
          {isAuthenticated ? <YourBets bets={bets.data} isLoading={bets.isLoading} /> : <SignedOutBets />}
        </section>

        <section className="min-w-0 lg:order-1 lg:col-span-2">
          <SectionHeader title={meta.hasPlayers ? "Top picks" : "Slate board"} to="/picks" linkLabel="See all" />
          {!meta.hasPlayers ? (
            <SlateBoard league={league} perSection={3} sections={["upsets", "coin_flips"]} />
          ) : picks.isLoading ? (
            <div className="grid grid-cols-[repeat(3,15rem)] gap-3 overflow-hidden sm:grid-cols-2 sm:overflow-visible lg:grid-cols-2 2xl:grid-cols-3">
              {Array.from({ length: 3 }).map((_, i) => <div key={i} className="skeleton h-48 rounded-card" />)}
            </div>
          ) : topSix.length ? (
            // Phone: a horizontal, snap-scrolling strip (the "quick browse").
            // sm and up: a grid.
            <div className={cn(
              "-mx-4 flex snap-x snap-mandatory gap-3 overflow-x-auto px-4 pb-1",
              "sm:mx-0 sm:grid sm:grid-cols-2 sm:overflow-visible sm:px-0 2xl:grid-cols-3"
            )}>
              {topSix.map((p) => (
                <PickCard key={`${p.game_id}-${p.player_id}-${p.prop}`} pick={p}
                          className="w-[15.5rem] shrink-0 snap-start sm:w-auto" />
              ))}
            </div>
          ) : (
            <Card className="flex items-center gap-3 p-4">
              <TrendingUp className="h-5 w-5 text-subtle" aria-hidden="true" />
              <p className="type-body">
                {meta.hasPlayers
                  ? "No picks for this slate yet - the model agrees with recent form on every starter."
                  : `${meta.name ?? meta.short_name} has game lines only - pick a game below for spreads, totals and moneylines.`}
              </p>
            </Card>
          )}
        </section>
      </div>

      {/* Every league has a slate board; CFB already shows it as its picks
          section above, so this is for the player leagues. */}
      {meta.hasPlayers ? (
        <section>
          <SectionHeader title="Slate board" to="/picks?view=board" linkLabel="See all" />
          <SlateBoard league={league} perSection={3} sections={["upsets", "coin_flips"]} />
        </section>
      ) : null}

      <section>
        <SectionHeader title="This week" to="/games" linkLabel="All games" />
        {schedule.isLoading ? (
          <div className="skeleton h-64 rounded-card" />
        ) : games.length ? (
          <Card className="overflow-hidden">
            <ul className="grid divide-y divide-line lg:grid-cols-2 lg:divide-y-0">
              {games.slice(0, 12).map((g, i) => (
                <li key={g.game_id} className={cn("lg:border-line", i >= 2 && "lg:border-t", i % 2 === 0 && "lg:border-r")}>
                  <GameRow game={g} league={league} />
                </li>
              ))}
            </ul>
          </Card>
        ) : (
          <Card className="p-4"><p className="type-body">No fixtures in the next week.</p></Card>
        )}
      </section>
    </div>
  );
}
