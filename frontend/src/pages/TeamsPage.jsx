// src/pages/TeamsPage.jsx - the Teams tab (/teams) and one team (/teams/:league/:id).

import React, { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import TeamRecord from "../components/data/TeamRecord.jsx";
import GameRow from "../components/data/GameRow.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import { InjuryTag } from "./PlayersPage.jsx";
import { useLeagues } from "../hooks/useLeagues.js";
import { useTeamDetail, useTeams } from "../hooks/useHub.js";
import { cn } from "../utils/cn.js";
import { useEnsureBackTarget } from "../utils/navigation.js";
import SeeAll from "../components/filters/SeeAll.jsx";
import { SportChips } from "../components/filters/FilterBar.jsx";
import { useUrlFilters } from "../hooks/useUrlFilters.js";
import { COPY } from "../copy/index.js";

const T = COPY.teams;

export function TeamsPage({ league: current }) {
  const { leagues } = useLeagues();
  // Shared sport tabs (26d), in the URL; a dozen teams, then "See all" with search (26e).
  const defaults = useMemo(() => ({ sport: current }), [current]);
  const [f, set] = useUrlFilters(defaults);
  const league = leagues.some((l) => l.id === f.sport) ? f.sport : current;
  const q = useTeams(league);
  const teams = q.data ?? [];
  const row = (t) => (
    <li>
      <Link to={`/teams/${t.league}/${t.id}`} className="flex min-h-12 items-center gap-3 py-2 pr-1 hover:bg-elevated">
        <span className="w-12 shrink-0"><TeamBadge brand={t.brand} abbr={t.abbr} size="sm" /></span>
        <span className="type-row min-w-0 flex-1 truncate">{t.name}</span>
        <TeamRecord record={t.record} />
      </Link>
    </li>
  );
  return (
    <div className="max-w-3xl space-y-4">
      <PageHeader title={T.title} subtitle={T.subtitle} className="!mb-2" />
      <div className="border-b border-line">
        <SportChips leagues={leagues} value={league} onChange={(v) => set({ sport: v })} allowAll={false} />
      </div>
      {q.isLoading ? <div className="skeleton h-72" /> : !teams.length ? (
        <EmptyState title={T.none} description={T.noneHint} />
      ) : (
        <SeeAll items={teams} limit={16} title={T.title} keyOf={(t) => t.id} render={row}
                searchText={(t) => `${t.name} ${t.abbr}`}
                listClassName="divide-y divide-line border-y-[1.5px] border-b-line border-t-line-strong"
                sheetListClassName="divide-y divide-line px-4" />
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
  if (q.isLoading) return <div className="space-y-6" aria-hidden="true"><div className="skeleton h-20" /><div className="skeleton h-72" /></div>;
  if (q.isError || !q.data) return <EmptyState tone="negative" title={T.loadFailed} description={q.error?.message} />;
  const { team, games, next_game: next, roster, defense } = q.data;
  const played = games.filter((g) => g.is_final).reverse();
  const upcoming = games.filter((g) => !g.is_final);
  const order = (p) => ROSTER_ORDER.indexOf(p.position_group) === -1 ? 99 : ROSTER_ORDER.indexOf(p.position_group);
  const shown = roster.filter((p) => showAll || p.is_primary).sort((a, b) => order(a) - order(b));

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <TeamBadge brand={team.brand} abbr={team.abbr} size="lg" />
        <div className="min-w-0 flex-1">
          <h1 className="type-title">{team.name}</h1>
          {team.record ? <p className="type-agate mt-1">{team.record}</p> : null}
        </div>
        {next ? (
          <Link to={`/matchups/${league}/${next.game_id}`}
                className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
            {T.nextGame}
          </Link>
        ) : null}
      </header>

      {defense?.length ? (
        <section aria-labelledby="defence" className="max-w-3xl">
          <SectionHead id="defence" title={T.defence} />
          <ul className="divide-y divide-line border-b border-line">
            {defense.map((d) => (
              <li key={d.bucket} className="flex min-h-11 flex-wrap items-baseline justify-between gap-2 py-2 text-[0.9375rem]">
                <span className="text-content">{d.text || `${d.label}: ${d.stat_label}`}</span>
                {d.adjusted_pct != null ? (
                  <span className={cn("font-mono text-sm tnum", d.adjusted_pct > 0 ? "text-positive" : d.adjusted_pct < 0 ? "text-negative" : "text-muted")}
                        title="Schedule-adjusted: against what the players it faced usually get">
                    {d.label} {d.adjusted_pct > 0 ? "+" : ""}{d.adjusted_pct}% vs usual
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <div className="grid gap-x-10 gap-y-8 lg:grid-cols-2">
        <section aria-labelledby="schedule" className="min-w-0">
          <SectionHead id="schedule" title={T.schedule} />
          {/* 26e: the next 3 and the last 3; the whole season behind "See all". */}
          <SeeAll items={[...upcoming.slice(0, 3), ...played.slice(0, 3), ...upcoming.slice(3), ...played.slice(3)]} limit={6}
                  title={T.schedule} keyOf={(g) => g.game_id}
                  listClassName="divide-y divide-line border-b border-line" sheetListClassName="divide-y divide-line px-4"
                  render={(g) => <li><GameRow game={g} league={league} compact /></li>} />
        </section>
        {roster.length ? (
          <section aria-labelledby="roster" className="min-w-0">
            <SectionHead id="roster" title={T.roster} />
            <ul className="divide-y divide-line border-b border-line">
              {shown.map((p) => (
                <li key={p.id}>
                  <Link to={`/players/${league}/${encodeURIComponent(p.id)}`} className="flex min-h-12 items-center gap-3 py-2 pr-1 hover:bg-elevated">
                    <span className="type-agate w-8 shrink-0">{p.position || ""}</span>
                    <span className="type-row min-w-0 flex-1 truncate">{p.name}</span>
                    <InjuryTag status={p.injury_status} />
                  </Link>
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => setShowAll((v) => !v)}
                    className="mt-1 inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
              {showAll ? COPY.game.starters : COPY.game.fullRoster}
            </button>
          </section>
        ) : null}
      </div>
    </div>
  );
}
