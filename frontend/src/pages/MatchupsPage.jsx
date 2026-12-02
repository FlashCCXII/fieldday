// src/pages/MatchupsPage.jsx  (the Games tab)
//
// Every fixture in the window as game rows (DESIGN.md, "Game row"), under a
// head per day in the viewer's own calendar. The same GameRow as Home, so a
// game looks identical in both places. The round is in each league's own word
// ("Week 13", "Matchweek 15"); out of season it says so and when it's back.

import React, { useMemo } from "react";
import { Link } from "react-router-dom";

import Button from "../components/ui/Button.jsx";
import GameRow from "../components/data/GameRow.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import { useSchedule } from "../hooks/useSchedule.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { useNow } from "../hooks/useNow.js";
import { formatDay, slateLabel, isFarSlate, daysUntil, localDayKey } from "../utils/games.js";
import { seasonMonth } from "../utils/league.js";
import { COPY } from "../copy/index.js";

const G = COPY.gamesPage;

export default function MatchupsPage({ league }) {
  const meta = useLeagueMeta(league);
  const now = useNow();
  const { data, isLoading, isError, error, refetch } = useSchedule(league);

  const grouped = useMemo(() => {
    const byDay = new Map();
    for (const m of data ?? []) {
      // The viewer's own calendar day (from the kickoff instant), not the
      // Eastern date: SNF is Monday morning in London.
      const key = localDayKey(m) ?? "tbc";
      if (!byDay.has(key)) byDay.set(key, []);
      byDay.get(key).push(m);
    }
    return [...byDay.entries()];
  }, [data]);

  // The backend falls back to the most recent completed slate when nothing is
  // scheduled: say so rather than letting finished games look upcoming.
  const allFinal = (data?.length ?? 0) > 0 && data.every((m) => m.is_final);
  // Out of season the backend still returns the last slate: label the page by
  // the season, not by that slate's date ("Fri, Oct 23" over MLB in December).
  const offseason = meta.in_season === false;
  const link = "inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline";
  const header = (
    <PageHeader
      overline={meta.short_name}
      title={offseason ? COPY.games.offseason : slateLabel(data, league, meta.sport) || G.title}
      subtitle={
        offseason ? COPY.games.backIn(seasonMonth(meta.season_starts), (data?.length ?? 0) > 0)
          : allFinal ? G.allFinal
          : isFarSlate(data) ? G.nextIn(daysUntil(data.find((g) => !g.is_final).game_date))
          : meta.hasPlayers ? G.pickPlayers
          : G.pickLines
      }
      actions={meta.isGameLines ? null : (
        <div className="flex items-center gap-5">
          {league === "nfl" ? <Link to="/past-weeks" className={link}>{G.pastWeeks}</Link> : null}
          <Link to="/projections" className={link}>{G.findPlayer}</Link>
        </div>
      )}
    />
  );

  if (isLoading) {
    return (
      <>
        {header}
        <ul className="divide-y divide-line border-t-[1.5px] border-line-strong" aria-hidden="true">
          {Array.from({ length: 8 }).map((_, i) => <li key={i} className="py-3"><div className="skeleton h-6" /></li>)}
        </ul>
      </>
    );
  }

  if (isError) {
    return (
      <>
        {header}
        <div className="space-y-3 border-t-[1.5px] border-line-strong py-4">
          <p className="type-body">{G.loadFailed}</p>
          <Button variant="secondary" size="sm" onClick={() => refetch()}>{G.tryAgain}</Button>
          {error?.message ? <p className="type-agate">{error.message}</p> : null}
        </div>
      </>
    );
  }

  if (!data?.length) {
    return (
      <>
        {header}
        <p className="type-body border-t-[1.5px] border-line-strong py-4">{G.none}</p>
      </>
    );
  }

  return (
    <>
      {header}
      <div className="space-y-8">
        {grouped.map(([day, games]) => (
          <section key={day} aria-label={formatDay(day, true)}>
            <SectionHead title={formatDay(day, true)} note={COPY.games.count(games.length)} />
            <ul className="divide-y divide-line border-b border-line">
              {games.map((g) => <li key={g.game_id}><GameRow game={g} league={league} now={now} withDay={false} /></li>)}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
