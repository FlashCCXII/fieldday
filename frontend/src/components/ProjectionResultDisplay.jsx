// src/components/ProjectionResultDisplay.jsx
import React from "react";
import { AlertCircle } from "lucide-react";

import Card, { CardBody } from "./ui/Card.jsx";
import Button from "./ui/Button.jsx";
import Input from "./ui/Input.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import StatTile from "./data/StatTile.jsx";
import RangeBar from "./data/RangeBar.jsx";
import HitRateMeter from "./data/HitRateMeter.jsx";
import BreakdownRow from "./data/BreakdownRow.jsx";
import { cn } from "../utils/cn.js";
import { formatNumber, formatSignedLine, formatStatValue } from "../utils/format.js";
import AvailabilityNotice from "./data/AvailabilityNotice";

const STAT_LABELS = {
  team: {
    nfl: {
      TEAM_POINTS: "Points",
      TOTAL_YARDS: "Total Yds",
      PASSING_YARDS: "Pass Yds",
      RUSHING_YARDS: "Rush Yds",
      COMBINED_SCORE: "Total",
      SPREAD: "Margin",
      MONEYLINE: "Winner",
    },
    nba: {
      TEAM_POINTS: "Points",
      TEAM_REB: "Rebounds",
      TEAM_AST: "Assists",
      SPREAD: "Margin",
      MONEYLINE: "Winner",
      COMBINED_SCORE: "Total",
    },
  },
  player: {
    nfl: {
      PASS_ATTEMPTS: "Pass Att",
      PASS_COMPLETIONS: "Comp",
      COMPLETION_PCT: "Comp %",
      PASSING_YARDS: "Pass Yds",
      PASSING_TDS: "Pass TD",
      INTERCEPTIONS: "INT",
      RUSHING_ATTEMPTS: "Rush Att",
      RUSHING_YARDS: "Rush Yds",
      RUSHING_TDS: "Rush TD",
      RECEPTIONS: "Rec",
      RECEIVING_YARDS: "Rec Yds",
      RECEIVING_TDS: "Rec TD",
      FUMBLES_LOST: "Fumbles",
      RUSH_REC_YARDS: "Rush+Rec Yds",
      PASS_RUSH_YARDS: "Pass+Rush Yds",
      KICKING_POINTS: "Kick Pts",
      FANTASY_HALF_PPR: "Fantasy",
      ANYTIME_TD: "Anytime TD",
    },
    nba: {
      PTS: "Points",
      REB: "Rebounds",
      AST: "Assists",
      STL: "Steals",
      BLK: "Blocks",
      FGM: "FGM",
      FGA: "FGA",
      "3PM": "3PM",
      "3PA": "3PA",
      TOV: "Turnovers",
    },
  },
};

function StatGridSkeleton() {
  return (
    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
      {Array.from({ length: 10 }).map((_, i) => (
        <div key={i} className="skeleton h-[4.75rem]" />
      ))}
    </div>
  );
}

export default function ProjectionResultDisplay({
  league,
  isTeam,
  summaryQuery,
  detailQuery,
  selectedProp,
  onPropSelect,
  line,
  setLine,
  betDirection,
  setBetDirection,
  isLoggedIn,
  onTrackBet,
  isTrackingBet,
}) {
  const labels = STAT_LABELS[isTeam ? "team" : "player"][league] || {};
  const summaryData = summaryQuery.data;
  const detailData = detailQuery.data;

  if (summaryQuery.isLoading) {
    return (
      <Card>
        <CardBody>
          <StatGridSkeleton />
        </CardBody>
      </Card>
    );
  }

  if (summaryQuery.isError) {
    return (
      <Card>
        <EmptyState
          icon={AlertCircle}
          tone="negative"
          title="Couldn't load projections"
          description={summaryQuery.error?.message}
          action={
            <Button variant="secondary" size="sm" onClick={() => summaryQuery.refetch()}>
              Retry
            </Button>
          }
        />
      </Card>
    );
  }

  if (!summaryData) return null;

  const entries = Object.entries(labels);
  const hasAnyValue = entries.some(([key]) => {
    const v = key === "MONEYLINE" ? summaryData.winner_name ?? summaryData.MONEYLINE : summaryData[key];
    return v !== null && v !== undefined && v !== "";
  });

  if (!hasAnyValue) {
    return (
      <Card>
        <EmptyState
          title="No projection data"
          description="The engine returned no values for this matchup — there may not be enough recent game history."
        />
      </Card>
    );
  }

  const lineLabel = formatSignedLine(betDirection, line);
  const numericLineEntered = line !== "" && !Number.isNaN(Number(line));

  return (
    <div className="space-y-5">
      <Card>
        <CardBody>
          <p className="mb-3 text-2xs font-semibold uppercase tracking-wider text-subtle">
            Projection summary — select a stat for detail
          </p>
          <div
            className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5"
            role="group"
            aria-label="Projected stats"
          >
            {entries.map(([key, label]) => (
              <StatTile
                key={key}
                statKey={key}
                label={label}
                value={
                  key === "MONEYLINE"
                    ? summaryData.winner_name ?? summaryData.MONEYLINE
                    : summaryData[key]
                }
                selected={selectedProp === key}
                onSelect={onPropSelect}
              />
            ))}
          </div>
        </CardBody>
      </Card>

      {selectedProp ? (
        <Card className="animate-fade-in">
          <CardBody className="space-y-6">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="text-base font-semibold tracking-tight text-content">
                {labels[selectedProp]}
              </h2>
              {detailQuery.isFetching ? (
                <span className="text-xs text-subtle">Updating…</span>
              ) : null}
            </div>

            {detailQuery.isLoading ? (
              <div className="space-y-3">
                <div className="skeleton h-16" />
                <div className="skeleton h-12" />
              </div>
            ) : detailQuery.isError ? (
              <EmptyState
                icon={AlertCircle}
                tone="negative"
                title="Couldn't load detail"
                description={detailQuery.error?.message}
                action={
                  <Button variant="secondary" size="sm" onClick={() => detailQuery.refetch()}>
                    Retry
                  </Button>
                }
              />
            ) : detailData ? (
              <>
                <AvailabilityNotice
                  status={detailData.analysis?.availability_status}
                  multiplier={detailData.analysis?.availability_multiplier}
                  className="mb-3"
                />

                {selectedProp === "MONEYLINE" ? (
                  <div>
                    <p className="text-2xs font-semibold uppercase tracking-wider text-subtle">
                      Projected winner
                    </p>
                    <p className="mt-1 text-2xl font-semibold tracking-tight text-content">
                      {detailData.analysis?.winner_name ?? "—"}
                    </p>
                  </div>
                ) : (
                  <RangeBar
                    label="Projection range"
                    lower={detailData.lower_bound}
                    upper={detailData.upper_bound}
                    projected={detailData.projected_stat}
                    line={numericLineEntered ? line : null}
                  />
                )}

                {detailData.likelihood ? (
                  <HitRateMeter likelihood={detailData.likelihood} lineLabel={lineLabel} />
                ) : null}

                <div>
                  <p className="mb-1 text-2xs font-semibold uppercase tracking-wider text-subtle">
                    Breakdown
                  </p>
                  {isTeam && detailData.analysis?.team_projected_score != null ? (
                    <>
                      <BreakdownRow
                        label="Team projected score"
                        value={formatNumber(detailData.analysis.team_projected_score)}
                      />
                      <BreakdownRow
                        label="Opponent projected score"
                        value={formatNumber(detailData.analysis?.opponent_projected_score)}
                      />
                    </>
                  ) : (
                    <>
                      <BreakdownRow
                        label="Recent 10 game avg"
                        value={formatStatValue(selectedProp, detailData.analysis?.recent_avg)}
                      />
                      <BreakdownRow
                        label="Last 4 vs opponent"
                        value={formatStatValue(selectedProp, detailData.analysis?.vs_opponent_avg)}
                      />
                      <BreakdownRow
                        label="Home / away avg"
                        value={`${formatStatValue(selectedProp, detailData.analysis?.home_avg)} / ${formatStatValue(
                          selectedProp,
                          detailData.analysis?.away_avg
                        )}`}
                      />
                    </>
                  )}
                </div>

                {isLoggedIn ? (
                  <div className="border-t border-line pt-5">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                      <Input
                        // A spread is entered as a MARGIN, not the way a book
                        // quotes it. "+7.5" means this team wins by 8 or more;
                        // a negative number means they lose by that much.
                        //
                        // Worth being explicit about, because the two read
                        // opposite ways round: a book writes a favourite as
                        // -7.5. Storing it as a margin is what lets spreads
                        // settle themselves, since OVER/UNDER then means the
                        // same thing it means on every other market.
                        label={selectedProp === "SPREAD" ? "Margin" : "Betting line"}
                        hint={
                          selectedProp === "SPREAD"
                            ? "Positive means this team wins by that much"
                            : undefined
                        }
                        type="text"
                        inputMode="decimal"
                        value={line}
                        onChange={(e) => setLine(e.target.value)}
                        placeholder={selectedProp === "SPREAD" ? "+7.5" : "25.5"}
                        error={
                          line !== "" && Number.isNaN(Number(line))
                            ? "Enter a number"
                            : undefined
                        }
                      />
                      <div
                        role="radiogroup"
                        aria-label="Bet direction"
                        className="flex gap-0.5 rounded-lg border border-line bg-canvas p-0.5"
                      >
                        {["OVER", "UNDER"].map((dir) => (
                          <button
                            key={dir}
                            type="button"
                            role="radio"
                            aria-checked={betDirection === dir}
                            onClick={() => setBetDirection(dir)}
                            className={cn(
                              "h-9 rounded-md px-4 text-sm font-medium capitalize transition-colors",
                              betDirection === dir
                                ? "bg-accent text-accent-fg"
                                : "text-muted hover:bg-elevated hover:text-content"
                            )}
                          >
                            {dir.toLowerCase()}
                          </button>
                        ))}
                      </div>
                    </div>

                    <Button
                      className="mt-4 w-full"
                      size="lg"
                      variant="secondary"
                      disabled={!numericLineEntered}
                      loading={isTrackingBet}
                      onClick={onTrackBet}
                    >
                      Track this bet
                    </Button>
                  </div>
                ) : (
                  <p className="border-t border-line pt-4 text-sm text-muted">
                    Sign in to enter a betting line and track this prop.
                  </p>
                )}
              </>
            ) : null}
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
