// src/pages/MatchupsPage.jsx  (the "Games" tab)
//
// Every fixture in the window as compact rows grouped by day - a fast,
// low-chrome scroll (docs/AUDIT-2026-09.md, M1). Uses the same GameRow as
// Home, so a game looks identical in both places.

import React, { useMemo } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, CalendarDays, Search, History } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import GameRow from "../components/data/GameRow.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { useSchedule } from "../hooks/useSchedule.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { formatDay, slateLabel, isFarSlate, daysUntil, localDayKey } from "../utils/games.js";
import { seasonMonth } from "../utils/league.js";
import { COPY } from "../copy/index.js";

export default function MatchupsPage({ league }) {
  const meta = useLeagueMeta(league);
  const { data, isLoading, isError, error, refetch } = useSchedule(league);

  const grouped = useMemo(() => {
    const byDay = new Map();
    for (const m of data ?? []) {
      // The viewer's own calendar day (from the kickoff instant), not the
      // Eastern date - SNF is Monday morning in London.
      const key = localDayKey(m) ?? "tbc";
      if (!byDay.has(key)) byDay.set(key, []);
      byDay.get(key).push(m);
    }
    return [...byDay.entries()];
  }, [data]);

  // The backend falls back to the most recent completed slate when nothing is
  // scheduled - say so rather than letting finished games look upcoming.
  const allFinal = (data?.length ?? 0) > 0 && data.every((m) => m.is_final);

  // Out of season the backend still returns the last slate: label the page by the season, not
  // by that slate's date ("Fri, Oct 23" over MLB in December).
  const offseason = meta.in_season === false;
  const header = (
    <PageHeader
      overline={meta.short_name}
      title={offseason ? COPY.games.offseason : slateLabel(data, league, meta.sport) || "Games"}
      subtitle={
        offseason
          ? COPY.games.backIn(seasonMonth(meta.season_starts), (data?.length ?? 0) > 0)
          : allFinal
          ? "Nothing scheduled - here are the latest results."
          : isFarSlate(data)
            ? `Next games in ${daysUntil(data.find((g) => !g.is_final).game_date)} days.`
            : meta.hasPlayers
              ? "Pick a game to see every player's projections."
              : "Pick a game for its spread, total and moneyline."
      }
      actions={meta.isGameLines ? null : (
        <div className="flex items-center gap-1">
        {league === "nfl" ? (
          <Link to="/past-weeks" className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm text-muted hover:bg-elevated hover:text-content">
            <History className="h-4 w-4" aria-hidden="true" />
            <span className="hidden sm:inline">Past weeks</span>
          </Link>
        ) : null}
        <Link to="/projections" className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm text-muted hover:bg-elevated hover:text-content">
          <Search className="h-4 w-4" aria-hidden="true" />
          <span className="hidden sm:inline">Find any player</span>
        </Link>
        </div>
      )}
    />
  );

  if (isLoading) {
    return (
      <>
        {header}
        <div className="space-y-2">{Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-14 rounded-card" />)}</div>
      </>
    );
  }

  if (isError) {
    return (
      <>
        {header}
        <Card>
          <EmptyState icon={AlertCircle} tone="negative" title="Couldn't load the schedule" description={error?.message}
                      action={<Button variant="secondary" size="sm" onClick={() => refetch()}>Retry</Button>} />
        </Card>
      </>
    );
  }

  if (!data?.length) {
    return (
      <>
        {header}
        <Card>
          <EmptyState icon={CalendarDays} title="No games scheduled"
                      description="Check back soon." />
        </Card>
      </>
    );
  }

  return (
    <>
      {header}
      <div className="space-y-6">
        {grouped.map(([day, games]) => (
          <section key={day}>
            <h2 className="type-overline mb-2 px-1">{formatDay(day, true)}</h2>
            <Card className="overflow-hidden">
              <ul className="divide-y divide-line">
                {games.map((g) => (
                  <li key={g.game_id}><GameRow game={g} league={league} /></li>
                ))}
              </ul>
            </Card>
          </section>
        ))}
      </div>
    </>
  );
}
