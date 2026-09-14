// src/pages/MatchupsPage.jsx
//
// Entry point of the matchup-first flow: every fixture in the window, pulled
// from the ingested schedule. Picking one scopes everything downstream to those
// two teams, which is what removes the repeated "type player, type team" step
// the old flow required for every single prop.

import React, { useMemo } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, CalendarDays, ChevronRight } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useSchedule } from "../hooks/useSchedule.js";
import { cn } from "../utils/cn.js";

const DAY_FORMAT = { weekday: "short", month: "short", day: "numeric" };

function formatDay(iso) {
  if (!iso) return "Date TBC";
  // Parse as a local date. `new Date("2026-09-14")` is parsed as UTC midnight,
  // which renders as the previous day for anyone west of Greenwich - including
  // every US timezone.
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, DAY_FORMAT);
}

function TeamLine({ name, abbr, score, isFinal, won }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span
        className={cn(
          "truncate text-sm",
          isFinal && won ? "font-semibold text-content" : "text-muted"
        )}
      >
        {name || abbr || "TBC"}
      </span>
      {isFinal ? (
        <span className={cn("tnum text-sm", won ? "font-semibold text-content" : "text-muted")}>
          {score}
        </span>
      ) : null}
    </div>
  );
}

function MatchupCard({ matchup, league }) {
  const { is_final: isFinal } = matchup;
  const homeWon = isFinal && matchup.home_score > matchup.away_score;
  const awayWon = isFinal && matchup.away_score > matchup.home_score;

  return (
    <Link
      to={`/matchups/${league}/${matchup.game_id}`}
      className="group block rounded-xl border border-line bg-surface p-4 transition-colors hover:border-line-strong hover:bg-elevated focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <span className="text-xs text-subtle">
          {formatDay(matchup.game_date)}
          {matchup.week ? ` · Week ${matchup.week}` : ""}
        </span>
        {isFinal ? <Badge tone="neutral">Final</Badge> : null}
      </div>

      <div className="space-y-1">
        <TeamLine
          name={matchup.away_team_name}
          abbr={matchup.away_team_abbr}
          score={matchup.away_score}
          isFinal={isFinal}
          won={awayWon}
        />
        <TeamLine
          name={matchup.home_team_name}
          abbr={matchup.home_team_abbr}
          score={matchup.home_score}
          isFinal={isFinal}
          won={homeWon}
        />
      </div>

      <div className="mt-3 flex items-center gap-1 text-xs font-medium text-accent-text">
        Build props
        <ChevronRight
          className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5"
          aria-hidden="true"
        />
      </div>
    </Link>
  );
}

export default function MatchupsPage({ league }) {
  const { data, isLoading, isError, error, refetch } = useSchedule(league);

  const grouped = useMemo(() => {
    const byDay = new Map();
    for (const m of data ?? []) {
      const key = m.game_date ?? "tbc";
      if (!byDay.has(key)) byDay.set(key, []);
      byDay.get(key).push(m);
    }
    return [...byDay.entries()];
  }, [data]);

  // The backend falls back to the most recent completed slate when nothing is
  // scheduled, so say which of the two the user is looking at rather than
  // letting finished games look like upcoming ones.
  const allFinal = (data?.length ?? 0) > 0 && data.every((m) => m.is_final);

  if (isLoading) {
    return (
      <div className="grid gap-3 sm:grid-cols-2">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="skeleton h-32 rounded-xl" />
        ))}
      </div>
    );
  }

  if (isError) {
    return (
      <Card>
        <EmptyState
          icon={AlertCircle}
          tone="negative"
          title="Couldn't load the schedule"
          description={error?.message}
          action={
            <Button variant="secondary" size="sm" onClick={() => refetch()}>
              Retry
            </Button>
          }
        />
      </Card>
    );
  }

  if (!data?.length) {
    return (
      <Card>
        <EmptyState
          icon={CalendarDays}
          title="No games scheduled"
          description={
            league === "nba"
              ? "No upcoming NBA fixtures found. If the season is under way, the schedule may not have been seeded yet."
              : "No upcoming NFL fixtures found. If the season is under way, the schedule may not have been seeded yet."
          }
        />
      </Card>
    );
  }

  return (
    <div className="space-y-5">
      {allFinal ? (
        <Card>
          <CardBody className="py-3">
            <p className="text-sm text-muted">
              Nothing scheduled in the next week — showing the most recent
              completed slate.
            </p>
          </CardBody>
        </Card>
      ) : null}

      {/* The only route to a player who isn't in a scheduled game - a bye
          week, a fixture past the window, or a hypothetical opponent. Kept as
          a quiet link rather than a tab, since it's the exception. */}
      <div className="flex justify-end">
        <Link
          to="/projections"
          className="rounded text-xs text-subtle underline-offset-2 hover:text-content hover:underline"
        >
          Looking for a player not in these games?
        </Link>
      </div>

      {grouped.map(([day, matchups]) => (
        <section key={day}>
          <h2 className="mb-2 text-sm font-semibold text-muted">{formatDay(day)}</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            {matchups.map((m) => (
              <MatchupCard key={m.game_id} matchup={m} league={league} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
