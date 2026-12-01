// src/pages/TeamsPage.jsx - the Teams tab (/teams) and one team (/teams/:league/:id).

import React, { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertCircle, ArrowRight, Shield } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import TeamRecord from "../components/data/TeamRecord.jsx";
import GameRow from "../components/data/GameRow.jsx";
import PlayerAvatar from "../components/data/PlayerAvatar.jsx";
import { InjuryTag } from "./PlayersPage.jsx";
import { useLeagues } from "../hooks/useLeagues.js";
import { useTeamDetail, useTeams } from "../hooks/useHub.js";
import { cn } from "../utils/cn.js";
import { useEnsureBackTarget } from "../utils/navigation.js";
import SeeAll from "../components/filters/SeeAll.jsx";
import { SportChips } from "../components/filters/FilterBar.jsx";
import { useUrlFilters } from "../hooks/useUrlFilters.js";

export function TeamsPage({ league: current }) {
  const { leagues } = useLeagues();
  // Shared sport chips (26d), in the URL; a dozen teams, then "See all" with search (26e).
  const defaults = useMemo(() => ({ sport: current }), [current]);
  const [f, set] = useUrlFilters(defaults);
  const league = leagues.some((l) => l.id === f.sport) ? f.sport : current;
  const q = useTeams(league);
  const teams = q.data ?? [];
  const card = (t) => (
    <Link to={`/teams/${t.league}/${t.id}`}
          className="flex items-center gap-3 rounded-card border border-line bg-surface px-3 py-2.5 hover:border-line-strong">
      <TeamBadge brand={t.brand} abbr={t.abbr} size="md" />
      <span className="min-w-0 flex-1 truncate text-sm font-semibold text-content">{t.name}</span>
      <TeamRecord record={t.record} />
    </Link>
  );
  return (
    <div className="space-y-4">
      <PageHeader title="Teams" subtitle="Schedules, results, rosters and how each defence plays." />
      <SportChips leagues={leagues} value={league} onChange={(v) => set({ sport: v })} allowAll={false} />
      {q.isLoading ? <div className="skeleton h-72 rounded-card" /> : !teams.length ? (
        <Card><EmptyState icon={Shield} title="No teams yet" description="This league's data hasn't loaded." /></Card>
      ) : (
        <SeeAll items={teams} limit={12} title="Teams" keyOf={(t) => t.id} render={card}
                searchText={(t) => `${t.name} ${t.abbr}`}
                listClassName="grid gap-2 sm:grid-cols-2 lg:grid-cols-3" sheetListClassName="grid gap-2 sm:grid-cols-2" />
      )}
    </div>
  );
}

const ROSTER_ORDER = ["QB", "RB", "WR", "TE", "K", "passer", "rusher", "receiver", "skater", "goalie", "batter", "pitcher", "forward", "midfielder", "defender", "keeper"];

export function TeamPage() {
  const { league, id } = useParams();
  useEnsureBackTarget("/teams");
  const q = useTeamDetail(league, id);
  const [showAll, setShowAll] = useState(false);
  if (q.isLoading) return <div className="space-y-4"><div className="skeleton h-24 rounded-card" /><div className="skeleton h-72 rounded-card" /></div>;
  if (q.isError || !q.data) {
    return <Card><EmptyState icon={AlertCircle} tone="negative" title="Couldn't load this team" description={q.error?.message} /></Card>;
  }
  const { team, games, next_game: next, roster, defense } = q.data;
  const played = games.filter((g) => g.is_final).reverse();
  const upcoming = games.filter((g) => !g.is_final);
  const order = (p) => ROSTER_ORDER.indexOf(p.position_group) === -1 ? 99 : ROSTER_ORDER.indexOf(p.position_group);
  const shown = roster.filter((p) => showAll || p.is_primary).sort((a, b) => order(a) - order(b));

  return (
    <div className="space-y-4">
      <Card className="flex items-center gap-4 p-4">
        <TeamBadge brand={team.brand} abbr={team.abbr} size="lg" />
        <div className="min-w-0 flex-1">
          <h1 className="font-display text-display-sm uppercase tracking-wide text-content">{team.name}</h1>
          <p className="type-meta">{team.record ?? ""}</p>
        </div>
        {next ? (
          <Link to={`/matchups/${league}/${next.game_id}`}
                className="inline-flex items-center gap-1 text-sm font-semibold text-accent-text hover:underline">
            Next game <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        ) : null}
      </Card>

      {defense?.length ? (
        <Card className="p-4">
          <p className="mb-2 text-2xs font-semibold uppercase tracking-wider text-subtle">Defence by position</p>
          <ul className="space-y-1.5 text-sm">
            {defense.map((d) => (
              <li key={d.bucket} className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="text-content">
                  {d.text || `${d.label}: ${d.stat_label}`}
                </span>
                {d.adjusted_pct != null ? (
                  <span className={cn("tnum text-xs", d.adjusted_pct > 0 ? "text-positive" : d.adjusted_pct < 0 ? "text-negative" : "text-muted")}
                        title="Schedule-adjusted: against what the players it faced usually get">
                    {d.label} {d.adjusted_pct > 0 ? "+" : ""}{d.adjusted_pct}% vs usual
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="overflow-hidden">
          <h2 className="border-b border-line px-4 py-2.5 type-title">Schedule & results</h2>
          {/* 26e: the next 3 and the last 3; the whole season behind "See all". */}
          <SeeAll items={[...upcoming.slice(0, 3), ...played.slice(0, 3), ...upcoming.slice(3), ...played.slice(3)]} limit={6} title="Schedule & results" keyOf={(g) => g.game_id}
                  listClassName="divide-y divide-line" className="pb-3 [&>div]:px-4"
                  render={(g) => <li><GameRow game={g} league={league} withDate /></li>} />
        </Card>
        {roster.length ? (
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
              <h2 className="type-title">Roster</h2>
              <button type="button" onClick={() => setShowAll((v) => !v)} className="text-xs font-semibold text-accent-text">
                {showAll ? "Starters & rotation" : "Full roster"}
              </button>
            </div>
            <ul className="divide-y divide-line">
              {shown.map((p) => (
                <li key={p.id}>
                  <Link to={`/players/${league}/${encodeURIComponent(p.id)}`} className="flex items-center gap-3 px-4 py-2 hover:bg-elevated">
                    <PlayerAvatar name={p.name} headshotUrl={p.headshot_url} teamColor={p.team_color} size="sm" />
                    <span className="min-w-0 flex-1 truncate text-sm font-medium text-content">{p.name}</span>
                    <InjuryTag status={p.injury_status} />
                    {p.position ? <span className="text-xs font-semibold text-muted">{p.position}</span> : null}
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}
      </div>
    </div>
  );
}
