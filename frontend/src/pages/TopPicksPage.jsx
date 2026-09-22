// src/pages/TopPicksPage.jsx
//
// The model's strongest disagreements with recent form, across every upcoming
// matchup, ranked.
//
// Two things this screen is careful NOT to claim:
//
//   1. It is not an edge against a sportsbook. There is no odds feed yet, so
//      there is no book price to subtract. The `line` shown is the player's
//      recent average rounded to a half point - a stand-in for where a book
//      would post, since props track recent form closely. When the feed lands
//      this becomes a real edge and the layout doesn't change.
//
//   2. It is not "highest confidence". Ranking by raw probability would fill
//      the list with exactly the picks the backtest found least reliable -
//      stated 85% hit 75.8%, stated 95% hit 83.8% - because those buckets are
//      populated only by low-variance players whose sd the model understates.
//      Anything over 80% is withheld server-side, and the ranking is by how
//      far the projection sits from recent form instead.

import React from "react";
import { Link } from "react-router-dom";
import { AlertCircle, ArrowDown, ArrowUp, Info, TrendingUp } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useTopPicks } from "../hooks/useSchedule.js";
import { cn } from "../utils/cn.js";

function PickRow({ pick, rank }) {
  const isOver = pick.direction === "OVER";
  const Icon = isOver ? ArrowUp : ArrowDown;
  const prop = pick.prop.replace(/_/g, " ").toLowerCase();

  return (
    <li>
      <Link
        to={`/matchups/${pick.league}/${pick.game_id}?player=${encodeURIComponent(
          pick.player_id
        )}&prop=${encodeURIComponent(pick.prop)}`}
        className={cn(
          "group flex items-center gap-3 border-t border-line px-4 py-3 transition-colors",
          "first:border-t-0 hover:bg-elevated",
          "focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
        )}
      >
        <span className="tnum w-5 shrink-0 text-xs text-subtle">{rank}</span>

        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <span className="truncate text-sm font-medium text-content group-hover:text-accent">
              {pick.player_name}
            </span>
            {pick.position ? (
              // "WR2", not "WR": the role is WHY this player made the list -
              // only roles a sportsbook actually prices are eligible.
              <span className="shrink-0 text-2xs text-subtle">
                {pick.position}
                {pick.depth_rank ?? ""}
              </span>
            ) : null}
          </div>
          <p className="mt-0.5 truncate text-xs text-subtle">
            <span
              className={cn(
                "font-semibold uppercase",
                isOver ? "text-positive" : "text-negative"
              )}
            >
              {pick.direction}
            </span>{" "}
            <span className="tnum">{pick.line}</span> {prop}
            <span className="text-muted"> · {pick.matchup}</span>
          </p>
        </div>

        <div className="shrink-0 text-right">
          {/* The projection against the line it's being judged on. Showing both
              is what makes the pick legible - a bare percentage says nothing
              about why the model likes it. */}
          <p className="tnum text-sm font-semibold text-content">
            {pick.projected}
            <span className="font-normal text-subtle"> vs {pick.line}</span>
          </p>
          <p className="tnum text-2xs text-muted">
            <Icon
              className={cn(
                "mr-0.5 inline h-3 w-3",
                isOver ? "text-positive" : "text-negative"
              )}
              aria-hidden="true"
            />
            {pick.gap_sds > 0 ? "+" : ""}
            {pick.gap_sds} sd from form · {pick.probability}%
          </p>
        </div>
      </Link>
    </li>
  );
}

export default function TopPicksPage({ league }) {
  const { data, isLoading, isError, error, refetch, isFetching } = useTopPicks(league);
  const picks = data || [];

  return (
    <div className="space-y-4">
      {/* Said plainly and up front, not buried in a tooltip. A user who thinks
          this is a list of profitable bets against a sportsbook has been
          misled by the screen, and that is the failure mode worth designing
          against. */}
      <Card>
        <CardBody className="flex gap-3 py-3.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-subtle" aria-hidden="true" />
          <div className="space-y-1 text-xs text-muted">
            <p>
              Where the model most disagrees with a player's recent form. Lines
              shown are recent averages, not sportsbook prices — no odds feed is
              connected yet, so these are not edges against a book.
            </p>
            <p>
              Only players and lines a sportsbook would plausibly list (starters
              and main rotation, no tiny lines), one pick per player. Picks above
              80% are withheld: backtesting shows the model is unreliable there.
            </p>
          </div>
        </CardBody>
      </Card>

      {isLoading ? (
        <Card>
          <div className="space-y-px p-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="skeleton h-14 rounded-lg" />
            ))}
          </div>
        </Card>
      ) : isError ? (
        <Card>
          <EmptyState
            icon={AlertCircle}
            tone="negative"
            title="Couldn't load top picks"
            description={error?.message}
            action={
              <Button variant="secondary" size="sm" onClick={() => refetch()}>
                Retry
              </Button>
            }
          />
        </Card>
      ) : !picks.length ? (
        <Card>
          <EmptyState
            icon={TrendingUp}
            title="Nothing to suggest yet"
            description={
              league === "nba"
                ? "No upcoming NBA games in range, or the model agrees with recent form on every starter."
                : "No upcoming NFL games in range, or the model agrees with recent form on every starter."
            }
          />
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
            <h2 className="text-sm font-semibold text-content">
              Top picks
              <span className="ml-1.5 text-muted">({picks.length})</span>
            </h2>
            <div className="flex items-center gap-2">
              {isFetching ? (
                <span className="text-2xs text-subtle">Updating…</span>
              ) : null}
              {/* Which slate this is. The list is scoped to one game week, so
                  saying which one is the difference between "these are the
                  picks" and "these are the picks for a week I have to infer". */}
              {picks[0]?.week != null ? (
                <Badge>Week {picks[0].week}</Badge>
              ) : null}
              <Badge>{league.toUpperCase()}</Badge>
            </div>
          </div>
          <ul>
            {picks.map((pick, i) => (
              <PickRow
                key={`${pick.game_id}-${pick.player_id}-${pick.prop}`}
                pick={pick}
                rank={i + 1}
              />
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
