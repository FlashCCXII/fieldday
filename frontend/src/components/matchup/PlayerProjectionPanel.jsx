// src/components/matchup/PlayerProjectionPanel.jsx
//
// The projection view, opened over the matchup screen instead of on its own
// route.
//
// Previously picking a player showed a projected number and nothing else, so
// anyone wanting the probability or the range had to leave, go to the
// Projections tab, and re-enter the same player and opponent by hand. This
// removes that round trip: same content, same hooks, rendered in place, with
// the over/under call the old view never made.
//
// Selections live in MatchupPage, so closing this returns to the roster with
// the slip untouched.

import React, { useEffect, useMemo, useState } from "react";
import { AlertCircle } from "lucide-react";

import Modal from "../ui/Modal.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import StatTile from "../data/StatTile.jsx";
import RangeBar from "../data/RangeBar.jsx";
import BreakdownRow from "../data/BreakdownRow.jsx";
import OverUnderCall from "../data/OverUnderCall.jsx";
import ConsistencyBadge from "../data/ConsistencyBadge.jsx";
import { useExtraStats } from "../../hooks/useExtraStats.js";
import PostedLines from "../data/PostedLines.jsx";
import { formatStatValue } from "../../utils/format.js";
import { useProjectionSummary, usePricedLine } from "../../hooks/useProjections.js";
import { priceLine, toHalfPoint } from "../../utils/lines.js";
import { selectionKey } from "../../contexts/BetSlipContext.jsx";
import AvailabilityNotice from "../data/AvailabilityNotice";
import LineGapNotice from "../data/LineGapNotice.jsx";
import { sdFromBounds } from "../../utils/lineGap.js";
import PlayerAvatar from "../data/PlayerAvatar.jsx";
import TeamBadge from "../data/TeamBadge.jsx";
import { DirectionToggle } from "../data/DirectionTag.jsx";
import LineStepper from "../data/LineStepper.jsx";
import FairLine from "../data/FairLine.jsx";
import { bookFromMargin, directionLabels, formatBookSpread, isSpread, isMoneyline, isYesNo } from "../../utils/spread.js";
import { cn } from "../../utils/cn.js";
import ProjectionBreakdown from "../data/ProjectionBreakdown.jsx";
import RecentGamesChart from "../data/RecentGamesChart.jsx";
import { DIRECTION, marketLabel } from "../../design/icons.js";

const DEBOUNCE_MS = 400;

/**
 * One projection overlay for BOTH players and teams.
 *
 * It was player-only, which left team markets stranded: the API returns
 * `team_props` for every matchup and nothing rendered them, so the only way to
 * project a team was the separate Projections page - re-selecting the team and
 * opponent by hand, which is exactly the step the matchup flow exists to
 * remove.
 *
 * `subject` is a player or a team; `mode` says which. Everything downstream -
 * the summary query, the detail query, the market list, the bet payload -
 * already had a team path, so this is mostly a matter of not hardcoding
 * "player".
 */
// Moneyline: who wins, as two plain percentages. No line, no over/under.
/** Yes/no markets: the chance of each answer, the picked side highlighted. */
function YesNoCall({ label, pYes, selected }) {
  const yes = pYes == null ? null : Math.round(pYes);
  return (
    <div className="grid grid-cols-2 gap-2">
      {[["OVER", "Yes", yes], ["UNDER", "No", yes == null ? null : 100 - yes]].map(([dir, word, p]) => (
        <div key={dir} className={cn("rounded-lg border p-3", selected === dir ? "border-accent/40 bg-accent/5" : "border-line")}>
          <p className="truncate text-xs text-muted">{label}: {word}</p>
          <p className="type-stat-lg tnum text-content">{p == null ? "—" : `${p}%`}</p>
        </div>
      ))}
    </div>
  );
}

function WinCall({ team, opponent, pWin }) {
  const mine = pWin == null ? null : Math.round(pWin);
  return (
    <div className="grid grid-cols-2 gap-2">
      {[[team, mine], [opponent, mine == null ? null : 100 - mine]].map(([name, p], i) => (
        <div key={i} className={cn("rounded-lg border p-3", i === 0 ? "border-accent/40 bg-accent/5" : "border-line")}>
          <p className="truncate text-xs text-muted">{name} win</p>
          <p className="type-stat-lg tnum text-content">{p == null ? "—" : `${p}%`}</p>
        </div>
      ))}
    </div>
  );
}

export default function PlayerProjectionPanel({
  open,
  onClose,
  subject: rawSubject,
  mode = "player",
  matchup,
  league,
  gameId,
  propKeys,
  selections,
  onAdd,
  onRemove, onTrack }) {
  const player = rawSubject;
  const isTeam = mode === "team";
  const [selectedProp, setSelectedProp] = useState(null);
  const [line, setLine] = useState("");
  const [debouncedLine, setDebouncedLine] = useState("");
  const [direction, setDirection] = useState("OVER");
  // True between picking a market and its fair line arriving: the line is
  // filled in once the server says where 50/50 is.
  const [awaitingFairLine, setAwaitingFairLine] = useState(false);

  // The subject's own side decides who the opponent is and whether they're
  // home. Identical for a team - it is the same two fields on the matchup.
  const opponent = useMemo(() => {
    if (!matchup || !player) return null;
    return player.is_home
      ? { id: matchup.away_team_id, name: matchup.away_team_name }
      : { id: matchup.home_team_id, name: matchup.home_team_name };
  }, [matchup, player]);

  const subject = useMemo(() => (player ? { id: player.id } : null), [player]);

  // A fresh player means fresh everything - carrying a line over from the last
  // player would silently attach it to a different prop.
  useEffect(() => {
    setSelectedProp(null);
    setLine("");
    setDebouncedLine("");
    setDirection("OVER");
  }, [player?.id]);

  useEffect(() => {
    const id = setTimeout(() => setDebouncedLine(line), DEBOUNCE_MS);
    return () => clearTimeout(id);
  }, [line]);

  const summary = useProjectionSummary({
    league,
    mode,
    subject,
    opponent,
    isHome: Boolean(player?.is_home),
    enabled: open,
    gameId,
  });

  // Lines on the ladder price instantly, so only an off-ladder typed value
  // needs the debounce - but debouncing everything is simpler and a ladder
  // lookup of a debounced value is still instant on every stepper click.
  const priced = usePricedLine({
    league,
    mode,
    subject,
    opponent,
    isHome: Boolean(player?.is_home),
    propType: selectedProp,
    line: priceLine(line, debouncedLine),
    direction,
    gameId,
  });

  // Pre-fill with the fair line once it arrives. Markets without a ladder
  // (team markets) fall back to the average, rounded to a posted half-point.
  useEffect(() => {
    if (!awaitingFairLine || !priced.fresh) return;
    setAwaitingFairLine(false);
    // A posted line first - that's the number the user is actually betting
    // against - then the model's fair line.
    if (priced.postedLines?.length) setLine(String(priced.postedLines[0].line));
    // Team game markets: the posted spread/total, when there is one.
    else if (priced.marketLine != null) setLine(String(priced.marketLine));
    else if (priced.fairLine != null) setLine(String(priced.fairLine));
    else setLine((cur) => cur || toHalfPoint(isSpread(selectedProp)
      ? bookFromMargin(priced.data?.projected_stat) : priced.data?.projected_stat));
  }, [awaitingFairLine, priced.fresh, priced.fairLine, priced.data, priced.postedLines, priced.marketLine]);

  const [tracked, setTracked] = useState(null);     // "key" once tracked, or "error"
  const [tracking, setTracking] = useState(false);
  const extra = useExtraStats(league, player?.id, open && mode === "player");
  if (!player || !matchup) return null;

  // Scoped to the player's position where the server says so - a kicker gets
  // FGM/FGA, not receiving yards. Falls back to the matchup-wide list rather
  // than rendering an empty grid.
  const baseMarkets = player.props?.length ? player.props : propKeys;
  // Plus anything the user added for this player ("+ Add stat").
  const markets = [...baseMarkets, ...extra.added.filter((m) => !baseMarkets.includes(m))];
  const addable = extra.available.filter((m) => !markets.includes(m));
  const detailData = priced.data;
  const moneyline = isMoneyline(selectedProp);
  const yesNo = isYesNo(selectedProp);
  const opponentName = player && matchup
    ? (player.is_home ? matchup.away_team_name ?? matchup.away_team_abbr : matchup.home_team_name ?? matchup.home_team_abbr)
    : null;
  const numericLine = line !== "" && !Number.isNaN(Number(line)) ? Number(line) : null;

  // Must match the slip's own key exactly, or "added" state and the remove
  // button silently stop working. Built by the context so there's one
  // definition rather than a copy here that can drift out of step.
  const key =
    selectedProp && gameId != null
      ? selectionKey({ league, gameId, subjectId: player.id, prop: selectedProp, kind: mode })
      : null;
  const alreadyAdded = Boolean(key && selections?.[key]);

  const handlePropSelect = (prop) => {
    if (prop === selectedProp) {
      setSelectedProp(null);
      return;
    }
    setSelectedProp(prop);
    // Anytime TD is a yes/no market whose line is always 0.5 ("scores at
    // least once"). Everything else waits for its fair line - NOT the
    // average, which on a skewed stat is a line the model says to take the
    // under on.
    if (isYesNo(prop)) {
      // Draw / both teams score: yes or no, nothing to step.
      setLine("0.5");
      setDirection("OVER");
      setAwaitingFairLine(false);
    } else if (prop === "ANYTIME_TD") {
      setLine("0.5");
      setAwaitingFairLine(false);
    } else if (isMoneyline(prop)) {
      // "Does this team win" - no line to pick, no over/under.
      setLine("0");
      setDirection("OVER");
      setAwaitingFairLine(false);
    } else {
      setLine("");
      setAwaitingFairLine(true);
    }
  };

  const addArgs = () => ({
      player,
      mode,
      prop: selectedProp,
      projected: summary.data?.[selectedProp] ?? null,
      line: String(numericLine),
      direction,
      opponentTeamId: opponent?.id,
  });
  const handleTrack = async () => {
    if (!onTrack || !selectedProp || numericLine == null) return;
    setTracking(true);
    try {
      await onTrack(addArgs());
      setTracked(`${selectedProp}|${numericLine}|${direction}`);
    } catch {
      setTracked("error");
    } finally {
      setTracking(false);
    }
  };
  const justTracked = tracked === `${selectedProp}|${numericLine}|${direction}`;

  const handleAdd = () => {
    if (!selectedProp || numericLine == null) return;
    onAdd({
      player,
      mode,
      prop: selectedProp,
      projected: summary.data?.[selectedProp] ?? null,
      line: String(numericLine),
      direction,
      opponentTeamId: opponent?.id,
    });
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      leading={
        isTeam ? (
          <TeamBadge brand={player.brand} abbr={player.team_abbr} size="md" />
        ) : (
          <PlayerAvatar name={player.name} headshotUrl={player.headshot_url} teamColor={player.team_color} size="md" />
        )
      }
      title={player.name}
      description={
        (isTeam
          ? `Team markets${(player.is_home ? matchup.home_record : matchup.away_record) ? ` · ${player.is_home ? matchup.home_record : matchup.away_record}` : ""}`
          : `${player.position ? `${player.position} · ` : ""}${player.team_abbr}`) +
        ` ${player.is_home ? "vs" : "@"} ` +
        `${player.is_home ? matchup.away_team_abbr : matchup.home_team_abbr}`
      }
      className="sm:max-w-3xl"
    >
      <div className="space-y-6">
        {/* --- Markets --- */}
        {summary.isLoading ? (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="skeleton h-[4.75rem]" />
            ))}
          </div>
        ) : summary.isError ? (
          <EmptyState
            icon={AlertCircle}
            tone="negative"
            title="No projection available"
            description="Not enough recent games to project this one."
          />
        ) : (
          <div>
            <p className="mb-2 text-2xs font-semibold uppercase tracking-wider text-subtle">
              Select a market
            </p>
            <div
              className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4"
              role="group"
              aria-label="Projected stats"
            >
              {markets.map((prop) => (
                <StatTile
                  key={prop}
                  statKey={prop}
                  label={marketLabel(prop)}
                  value={summary.data?.[prop]}
                  selected={selectedProp === prop}
                  onSelect={handlePropSelect}
                />
              ))}
            </div>
            {addable.length ? (
              <label className="mt-2 inline-flex items-center gap-2 text-xs text-muted">
                <span className="font-semibold text-accent-text">+ Add stat</span>
                <select value="" aria-label="Add a stat"
                        onChange={(e) => { if (e.target.value) { extra.add(e.target.value); handlePropSelect(e.target.value); } }}
                        className="rounded-md border border-line bg-canvas px-2 py-1 text-xs text-content">
                  <option value="">Choose…</option>
                  {addable.map((m) => <option key={m} value={m}>{marketLabel(m)}</option>)}
                </select>
              </label>
            ) : null}
          </div>
        )}

        {/* --- Detail for the chosen market --- */}
        {selectedProp ? (
          <div className="animate-fade-in space-y-5 border-t border-line pt-5">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="type-section">{marketLabel(selectedProp)}</h3>
              {priced.isFetching ? (
                <span className="text-xs text-subtle">Updating…</span>
              ) : null}
            </div>

            {yesNo ? (
              <DirectionToggle value={direction} onChange={setDirection} labels={directionLabels(selectedProp)} />
            ) : null}
            {moneyline || yesNo ? null : <>
            <FairLine
              market={selectedProp}
              fairLine={priced.fairLine}
              mean={priced.fresh ? detailData?.projected_stat : null}
              onUse={setLine}
              isCurrent={numericLine === priced.fairLine}
              source={priced.fresh ? detailData?.line_source : null}
              modelEstimate={priced.modelEstimate}
              marketLine={priced.marketLine}
            />

            <PostedLines lines={priced.postedLines} current={numericLine} onUse={setLine} />

            <div>
              <p id="panel-line-label" className="mb-1.5 text-sm font-medium text-muted">
                Your line
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <LineStepper
                  id="panel-line"
                  label="Your line"
                  value={line}
                  onChange={setLine}
                  ladder={priced.ladder}
                  allowNegative={isSpread(selectedProp)}
                  invalid={line !== "" && numericLine == null}
                />
                <DirectionToggle value={direction} onChange={setDirection}
                                 labels={directionLabels(selectedProp)} />
              </div>
            </div>
            </>}

            {priced.isLoading ? (
              <div className="skeleton h-20" />
            ) : priced.isError ? (
              <p role="alert" className="text-sm text-negative">
                {priced.error?.message || "Couldn't load the detail for this market."}
              </p>
            ) : detailData ? (
              <>
                <AvailabilityNotice
                  status={detailData.analysis?.availability_status}
                  multiplier={detailData.analysis?.availability_multiplier}
                  className="mb-3"
                />
                <LineGapNotice projected={detailData.projected_stat}
                               postedLine={priced.postedLines?.[0]?.line}
                               sd={sdFromBounds(detailData.projected_stat, detailData.upper_bound)} className="mb-3" />

                {moneyline ? (
                  <WinCall team={player.name} opponent={opponentName} pWin={priced.pOver} />
                ) : yesNo ? (
                  <YesNoCall label={marketLabel(selectedProp)} pYes={priced.pOver} selected={direction} />
                ) : <OverUnderCall
                  projected={detailData.projected_stat}
                  line={line}
                  pOver={priced.pOver}
                  pUnder={priced.pUnder}
                  selected={direction}
                  market={selectedProp}
                  subjectName={player.name}
                />}
                <ConsistencyBadge consistency={priced.fresh ? detailData.consistency : null} className="mt-1.5" />

                {/* How this defence has played against the position (NFL). */}
                {priced.fresh && detailData.defense_context ? (
                  <div className="rounded-lg border border-line bg-surface px-3 py-2 text-sm">
                    <p className="text-content">{detailData.defense_context.text}</p>
                    {detailData.defense_context.adjusted_note ? (
                      <p className="mt-0.5 text-xs text-muted">{detailData.defense_context.adjusted_note}</p>
                    ) : null}
                  </div>
                ) : null}

                {/* A margin range against a book-style line would read
                    backwards, so spreads skip it. */}
                {isSpread(selectedProp) || moneyline || yesNo ? null : <RangeBar
                  label="Worst case to best case"
                  lower={detailData.lower_bound}
                  upper={detailData.upper_bound}
                  projected={detailData.projected_stat}
                  line={numericLine}
                />}

                {yesNo ? null : <RecentGamesChart games={detailData.recent_games} line={line} />}

                {yesNo ? null : detailData.breakdown ? (
                  <ProjectionBreakdown market={selectedProp} steps={detailData.breakdown} />
                ) : (
                  // Composite, rate, binary and team markets aren't one chain of
                  // steps, so they keep the plain averages.
                  <div>
                    <p className="mb-1 text-2xs font-semibold uppercase tracking-wider text-subtle">
                      Breakdown
                    </p>
                    <BreakdownRow
                      label="Recent form"
                      value={formatStatValue(selectedProp, detailData.analysis?.recent_avg)}
                    />
                    <BreakdownRow
                      label="Vs this opponent"
                      value={formatStatValue(selectedProp, detailData.analysis?.vs_opponent_avg)}
                    />
                    <BreakdownRow
                      label="Home / away"
                      value={`${formatStatValue(selectedProp, detailData.analysis?.home_avg)} / ${formatStatValue(
                        selectedProp,
                        detailData.analysis?.away_avg
                      )}`}
                    />
                  </div>
                )}

                {tracked === "error" ? <p role="alert" className="text-sm text-negative">Couldn't track that - try again.</p> : null}
                {alreadyAdded ? (
                  <Button
                    variant="secondary"
                    size="lg"
                    className="w-full"
                    onClick={() => onRemove(key)}
                  >
                    Remove from slip
                  </Button>
                ) : (
                  <div className="flex gap-2">
                  <Button
                    size="lg"
                    className="min-w-0 flex-1"
                    disabled={numericLine == null}
                    onClick={handleAdd}
                  >
                    {["Out", "Doubtful"].includes(detailData?.analysis?.availability_status)
                      ? `Add anyway - ${detailData.analysis.availability_status.toLowerCase()}`
                      : moneyline
                      ? `Add ${player.name} to win`
                      : yesNo
                      ? `Add ${marketLabel(selectedProp).toLowerCase()}: ${direction === "UNDER" ? "no" : "yes"}`
                      : isSpread(selectedProp)
                      ? `Add ${player.name} ${numericLine == null ? "—" : formatBookSpread(numericLine)}${direction === "UNDER" ? " (doesn't cover)" : ""} to slip`
                      : `Add ${DIRECTION[direction].label.toLowerCase()} ${numericLine ?? "—"} to slip`}
                  </Button>
                  {onTrack ? (
                    <Button size="lg" variant="secondary" className="shrink-0"
                            disabled={numericLine == null || tracking || justTracked}
                            loading={tracking} onClick={handleTrack}
                            title="Track it now, without the slip">
                      {justTracked ? "Tracked ✓" : "Track now"}
                    </Button>
                  ) : null}
                  </div>
                )}
              </>
            ) : null}
          </div>
        ) : null}
      </div>
    </Modal>
  );
}
