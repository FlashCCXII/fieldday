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
import { cn } from "../../utils/cn.js";
import { formatStatValue } from "../../utils/format.js";
import { useProjectionSummary, useProjectionDetail } from "../../hooks/useProjections.js";
import { selectionKey } from "../../contexts/BetSlipContext.jsx";
import AvailabilityNotice from "../data/AvailabilityNotice";

const DEBOUNCE_MS = 400;

/** Round a projection to the nearest half, which is how lines are posted. */
function toHalfPoint(value) {
  if (value == null || Number.isNaN(Number(value))) return "";
  return String(Math.round(Number(value) * 2) / 2);
}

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
  onRemove,
}) {
  const player = rawSubject;
  const isTeam = mode === "team";
  const [selectedProp, setSelectedProp] = useState(null);
  const [line, setLine] = useState("");
  const [debouncedLine, setDebouncedLine] = useState("");
  const [direction, setDirection] = useState("OVER");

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
  });

  const detail = useProjectionDetail({
    league,
    mode,
    subject,
    opponent,
    isHome: Boolean(player?.is_home),
    propType: selectedProp,
    line: debouncedLine,
    direction,
  });

  if (!player || !matchup) return null;

  // Scoped to the player's position where the server says so - a kicker gets
  // FGM/FGA, not receiving yards. Falls back to the matchup-wide list rather
  // than rendering an empty grid.
  const markets = player.props?.length ? player.props : propKeys;
  const detailData = detail.data;
  const numericLine = line !== "" && !Number.isNaN(Number(line)) ? Number(line) : null;

  // The detail endpoint returns the likelihood for the direction that was
  // asked for. P(under) is the complement, so one request covers both sides -
  // no need to re-query when the user flips the toggle.
  const likelihood = detailData?.likelihood?.percentage ?? null;
  const pOver =
    likelihood == null ? null : direction === "OVER" ? likelihood : 100 - likelihood;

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
    const projected = summary.data?.[prop];
    // Pre-fill from the projection: the common case is nudging a posted line
    // by half a point, not typing a number from scratch.
    setLine(toHalfPoint(projected));
  };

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
      title={player.name}
      description={
        (isTeam
          ? "Team markets"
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
            description={`Not enough game history for this ${isTeam ? "team" : "player"}. You can still track a line manually from the roster.`}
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
                  label={prop.replace(/_/g, " ")}
                  value={summary.data?.[prop]}
                  selected={selectedProp === prop}
                  onSelect={handlePropSelect}
                />
              ))}
            </div>
          </div>
        )}

        {/* --- Detail for the chosen market --- */}
        {selectedProp ? (
          <div className="animate-fade-in space-y-5 border-t border-line pt-5">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="text-sm font-semibold text-content">
                {selectedProp.replace(/_/g, " ")}
              </h3>
              {detail.isFetching ? (
                <span className="text-xs text-subtle">Updating…</span>
              ) : null}
            </div>

            <div>
              <label
                htmlFor="panel-line"
                className="mb-1.5 block text-sm font-medium text-muted"
              >
                Betting line
              </label>
              <div className="flex gap-2">
                <input
                  id="panel-line"
                  type="number"
                  step="0.5"
                  inputMode="decimal"
                  value={line}
                  onChange={(e) => setLine(e.target.value)}
                  placeholder="Line"
                  className="tnum h-10 w-28 rounded-lg border border-line bg-canvas px-3 text-sm text-content focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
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
                      aria-checked={direction === dir}
                      onClick={() => setDirection(dir)}
                      className={cn(
                        "rounded-md px-4 text-sm font-medium capitalize transition-colors",
                        direction === dir
                          ? "bg-accent text-accent-fg"
                          : "text-muted hover:bg-elevated hover:text-content"
                      )}
                    >
                      {dir.toLowerCase()}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {detail.isLoading ? (
              <div className="skeleton h-20" />
            ) : detail.isError ? (
              <p role="alert" className="text-sm text-negative">
                {detail.error?.message || "Couldn't load the detail for this market."}
              </p>
            ) : detailData ? (
              <>
                <AvailabilityNotice
                  status={detailData.analysis?.availability_status}
                  multiplier={detailData.analysis?.availability_multiplier}
                  className="mb-3"
                />

                <OverUnderCall
                  projected={detailData.projected_stat}
                  line={line}
                  pOver={pOver}
                  selected={direction}
                />

                <RangeBar
                  label="Boom / bust range"
                  lower={detailData.lower_bound}
                  upper={detailData.upper_bound}
                  projected={detailData.projected_stat}
                  line={numericLine}
                />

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
                  <Button
                    size="lg"
                    className="w-full"
                    disabled={numericLine == null}
                    onClick={handleAdd}
                  >
                    Add {direction.toLowerCase()} {numericLine ?? "—"} to slip
                  </Button>
                )}
              </>
            ) : null}
          </div>
        ) : null}
      </div>
    </Modal>
  );
}
