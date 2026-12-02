// src/components/ProjectionResultDisplay.jsx
import React from "react";
import { AlertCircle } from "lucide-react";

import Card, { CardBody } from "./ui/Card.jsx";
import Button from "./ui/Button.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import StatTile from "./data/StatTile.jsx";
import RangeBar from "./data/RangeBar.jsx";
import HitRateMeter from "./data/HitRateMeter.jsx";
import BreakdownRow from "./data/BreakdownRow.jsx";
import { formatNumber, formatSignedLine, formatStatValue } from "../utils/format.js";
import AvailabilityNotice from "./data/AvailabilityNotice";
import LineGapNotice from "./data/LineGapNotice.jsx";
import { sdFromBounds } from "../utils/lineGap.js";
import { DirectionToggle } from "./data/DirectionTag.jsx";
import LineStepper from "./data/LineStepper.jsx";
import FairLine from "./data/FairLine.jsx";
import { directionLabels, isSpread } from "../utils/spread.js";
import ProjectionBreakdown from "./data/ProjectionBreakdown.jsx";
import RecentGamesChart from "./data/RecentGamesChart.jsx";
import { COPY } from "../copy/index.js";

const STAT_LABELS = {
  team: {
    nfl: {
      TEAM_POINTS: "Points",
      TOTAL_YARDS: "Total Yds",
      PASSING_YARDS: "Pass Yds",
      RUSHING_YARDS: "Rush Yds",
      COMBINED_SCORE: "Total",
      SPREAD: "Spread",
      MONEYLINE: "Winner",
    },
    nba: {
      TEAM_POINTS: "Points",
      TEAM_REB: "Rebounds",
      TEAM_AST: "Assists",
      SPREAD: "Spread",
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
          description="Not enough recent games to project this one."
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
          <p className="type-overline mb-3">Projection summary — select a stat for detail</p>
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
              <h2 className="type-section">{labels[selectedProp]}</h2>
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
                <FairLine
                  market={selectedProp}
                  fairLine={detailQuery.fairLine}
                  mean={detailQuery.fresh ? detailData.projected_stat : null}
                  onUse={isLoggedIn ? setLine : undefined}
                  isCurrent={numericLineEntered && Number(line) === detailQuery.fairLine}
                  source={detailQuery.fresh ? detailData.line_source : null}
                  modelEstimate={detailQuery.modelEstimate}
                />

                <AvailabilityNotice
                  status={detailData.analysis?.availability_status}
                  multiplier={detailData.analysis?.availability_multiplier}
                  className="mb-3"
                />
                <LineGapNotice projected={detailData.projected_stat}
                               postedLine={detailQuery.postedLines?.[0]?.line}
                               sd={sdFromBounds(detailData.projected_stat, detailData.upper_bound)} className="mb-3" />

                {selectedProp === "MONEYLINE" ? (
                  <div>
                    <p className="text-2xs font-semibold uppercase tracking-wider text-subtle">
                      Projected winner
                    </p>
                    <p className="mt-1 text-2xl font-semibold tracking-tight text-content">
                      {detailData.analysis?.winner_name ?? "—"}
                    </p>
                  </div>
                ) : isSpread(selectedProp) ? null : (
                  <RangeBar
                    label="Projection range"
                    lower={detailData.lower_bound}
                    upper={detailData.upper_bound}
                    projected={detailData.projected_stat}
                    line={numericLineEntered ? line : null}
                  />
                )}

                {detailQuery.pct != null ? (
                  <HitRateMeter
                    likelihood={{ percentage: detailQuery.pct, text: detailQuery.pctText }}
                    lineLabel={lineLabel}
                    direction={betDirection}
                  />
                ) : null}

                <RecentGamesChart games={detailData.recent_games} line={line} />

                {detailData.breakdown ? (
                  <ProjectionBreakdown market={selectedProp} steps={detailData.breakdown} />
                ) : (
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
                )}

                {isLoggedIn ? (
                  <div className="border-t border-line pt-5">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                      {/*
                        A spread is entered the way a book quotes it: -7.5
                        means this team is favoured by 7.5. It's converted to
                        a margin only at the API boundary (utils/spread.js),
                        which is what lets spreads settle like any other
                        over/under.
                      */}
                      <div>
                        <p className="mb-1.5 text-sm font-medium text-muted">
                          {selectedProp === "SPREAD" ? "Spread" : "Your line"}
                        </p>
                        <LineStepper
                          id="projection-line"
                          label={selectedProp === "SPREAD" ? "Spread" : "Your line"}
                          value={line}
                          onChange={setLine}
                          ladder={detailQuery.ladder}
                          allowNegative={selectedProp === "SPREAD"}
                          invalid={line !== "" && Number.isNaN(Number(line))}
                        />
                        {selectedProp === "SPREAD" ? (
                          <p className="mt-1 text-xs text-subtle">Book style: −7 means favoured by 7</p>
                        ) : null}
                      </div>
                      <DirectionToggle value={betDirection} onChange={setBetDirection}
                                       labels={directionLabels(selectedProp)} />
                    </div>

                    <Button
                      className="mt-4 w-full"
                      size="lg"
                      variant="secondary"
                      disabled={!numericLineEntered}
                      loading={isTrackingBet}
                      onClick={onTrackBet}
                    >
                      Save this pick
                    </Button>
                  </div>
                ) : (
                  <p className="border-t border-line pt-4 text-sm text-muted">
                    {COPY.picks.signInToTrack}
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
