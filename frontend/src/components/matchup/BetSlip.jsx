// src/components/matchup/BetSlip.jsx
//
// The accumulating slip. Selections from players across ANY matchup gather
// here, get a line and a side, and are submitted together.
//
// Three things testers asked for, all of which follow from the slip no longer
// being scoped to one screen:
//
//   * It survives navigation, so a row may refer to a game the user isn't
//     looking at. Rows from elsewhere say which matchup they came from -
//     otherwise two players from different weeks look identical.
//   * Each row shows its own hit probability, so the strength of the whole
//     slip is readable without reopening every projection.
//   * Clicking a row returns to that player's projection. In this matchup
//     that's the overlay; elsewhere it navigates first.

import React from "react";
import { useNavigate } from "react-router-dom";
import { ChevronRight, Trash2, X } from "lucide-react";

import Button from "../ui/Button.jsx";
import { useProjectionDetail } from "../../hooks/useProjections.js";
import { cn } from "../../utils/cn.js";

function DirectionToggle({ value, onChange, disabled, labelledBy }) {
  return (
    <div
      role="radiogroup"
      aria-labelledby={labelledBy}
      className="flex gap-0.5 rounded-md border border-line bg-canvas p-0.5"
    >
      {["OVER", "UNDER"].map((side) => (
        <button
          key={side}
          type="button"
          role="radio"
          aria-checked={value === side}
          disabled={disabled}
          onClick={() => onChange(side)}
          className={cn(
            "rounded px-2 py-1 text-2xs font-semibold uppercase transition-colors",
            value === side
              ? side === "OVER"
                ? "bg-positive/15 text-positive"
                : "bg-negative/15 text-negative"
              : "text-subtle hover:text-content"
          )}
        >
          {side}
        </button>
      ))}
    </div>
  );
}

/**
 * The probability of THIS row's pick, at the line currently typed into it.
 *
 * Deliberately the same `useProjectionDetail` the overlay uses, with the same
 * query key, so a row whose line matches what the overlay already fetched is
 * served from cache rather than costing a second request. Editing the line
 * re-prices the row, because a probability shown against a different number
 * than the one beside it is worse than showing none.
 */
function RowProbability({ selection }) {
  const numericLine =
    selection.line !== "" && !Number.isNaN(Number(selection.line))
      ? Number(selection.line)
      : null;

  const detail = useProjectionDetail({
    league: selection.league,
    // Was hardcoded "player", so a TEAM row called the player endpoint with a
    // team id and came back with an error or a number for someone else. The
    // slip already records which kind each selection is.
    mode: selection.kind === "team" ? "team" : "player",
    subject: { id: selection.subjectId },
    opponent: { id: selection.opponentTeamId },
    isHome: selection.isHome,
    propType: selection.prop,
    line: numericLine,
    direction: selection.direction,
  });

  if (numericLine == null) {
    return <span className="text-2xs text-subtle">needs a line</span>;
  }
  if (detail.isPending) {
    return <span className="skeleton inline-block h-4 w-10 rounded" aria-hidden="true" />;
  }

  // The endpoint returns the likelihood for the direction it was asked about,
  // so this is already the probability of the side the user picked - no
  // complement needed here.
  const pct = detail.data?.likelihood?.percentage ?? null;
  if (pct == null) {
    return <span className="text-2xs text-subtle">—</span>;
  }

  return (
    <span
      className={cn(
        "tnum text-sm font-semibold",
        // Colour the read, not the side: a 40% over is a weak pick even though
        // "over" is the optimistic-sounding direction.
        pct >= 60 ? "text-positive" : pct < 45 ? "text-negative" : "text-content"
      )}
      title={`Model gives this pick a ${pct}% chance`}
    >
      {pct}%
    </span>
  );
}

function SlipRow({ selection, onChange, onRemove, onOpen, fromElsewhere }) {
  const lineId = `line-${selection.key}`;
  const sideId = `side-${selection.key}`;
  const missingLine = selection.line === "";

  return (
    <li className="flex items-start gap-3 border-t border-line px-4 py-3 first:border-t-0">
      <div className="min-w-0 flex-1">
        <button
          type="button"
          onClick={() => onOpen(selection)}
          className={cn(
            "group flex w-full items-center gap-1 rounded text-left",
            "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          )}
          aria-label={`Open the projection for ${selection.subjectName} ${selection.prop.replace(/_/g, " ")}`}
        >
          <span className="truncate text-sm font-medium text-content group-hover:text-accent">
            {selection.subjectName}
          </span>
          <ChevronRight
            className="h-3.5 w-3.5 shrink-0 text-subtle group-hover:text-accent"
            aria-hidden="true"
          />
        </button>
        <p id={sideId} className="mt-0.5 text-xs text-subtle">
          {selection.prop.replace(/_/g, " ")}
          {selection.projected != null ? (
            <span className="tnum"> · proj {selection.projected}</span>
          ) : null}
        </p>
        {/* Only worth saying for rows from another game - on the matchup that
            produced them it's noise repeated down the whole slip. */}
        {fromElsewhere && selection.matchupLabel ? (
          <p className="mt-0.5 truncate text-2xs text-muted">{selection.matchupLabel}</p>
        ) : null}
      </div>

      <div className="flex shrink-0 flex-col items-end justify-center self-stretch pr-1">
        <RowProbability selection={selection} />
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <DirectionToggle
          value={selection.direction}
          labelledBy={sideId}
          onChange={(direction) => onChange(selection.key, { direction })}
        />
        <div>
          <label htmlFor={lineId} className="sr-only">
            Line for {selection.subjectName} {selection.prop}
          </label>
          <input
            id={lineId}
            type="number"
            step="0.5"
            inputMode="decimal"
            value={selection.line}
            placeholder="Line"
            aria-invalid={missingLine || undefined}
            onChange={(e) => onChange(selection.key, { line: e.target.value })}
            className={cn(
              "tnum h-8 w-20 rounded-md border bg-canvas px-2 text-sm text-content",
              "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              missingLine ? "border-negative/50" : "border-line"
            )}
          />
        </div>
        <button
          type="button"
          onClick={() => onRemove(selection.key)}
          aria-label={`Remove ${selection.subjectName} ${selection.prop}`}
          className="rounded-md p-1.5 text-subtle transition-colors hover:bg-elevated hover:text-negative"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </li>
  );
}

export default function BetSlip({
  selections,
  onChange,
  onRemove,
  onClear,
  onSubmit,
  submitting,
  isLoggedIn,
  error,
  currentLeague,
  currentGameId,
  onOpenSelection,
}) {
  const navigate = useNavigate();
  const count = selections.length;
  if (count === 0) return null;

  const isHere = (s) =>
    s.league === currentLeague && String(s.gameId) === String(currentGameId);

  const handleOpen = (selection) => {
    // Same matchup: hand it back to the page, which has the roster loaded and
    // can open the overlay without a round trip. Different matchup: navigate,
    // and let that page open the overlay once its roster arrives.
    if (isHere(selection)) {
      onOpenSelection?.(selection);
      return;
    }
    // Team rows say which SIDE, not an id: the destination page builds the
    // team subject from the fixture, and a team id passed as ?player= would be
    // looked up among players and open nothing (or someone else).
    const subjectParam =
      selection.kind === "team"
        ? `team=${selection.isHome ? "home" : "away"}`
        : `player=${encodeURIComponent(selection.subjectId)}`;
    navigate(
      `/matchups/${selection.league}/${selection.gameId}?${subjectParam}&prop=${encodeURIComponent(
        selection.prop
      )}`
    );
  };

  const incomplete = selections.filter((s) => s.line === "" || Number.isNaN(Number(s.line)));
  const canSubmit = isLoggedIn && incomplete.length === 0 && !submitting;

  return (
    // Sticky rather than fixed so it sits inside the page's scroll container
    // and never covers the roster it was built from.
    <div className="sticky bottom-4 z-30 rounded-xl border border-line-strong bg-surface shadow-lg">
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <h2 className="text-sm font-semibold text-content">
          Bet slip
          <span className="ml-1.5 text-muted">({count})</span>
        </h2>
        <button
          type="button"
          onClick={onClear}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-subtle hover:bg-elevated hover:text-content"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          Clear
        </button>
      </div>

      {/* Capped height so a long slip can't push the submit button off screen. */}
      <ul className="max-h-64 overflow-y-auto border-t border-line">
        {selections.map((selection) => (
          <SlipRow
            key={selection.key}
            selection={selection}
            onChange={onChange}
            onRemove={onRemove}
            onOpen={handleOpen}
            fromElsewhere={!isHere(selection)}
          />
        ))}
      </ul>

      <div className="space-y-2 border-t border-line px-4 py-3">
        {error ? (
          <p role="alert" className="text-sm text-negative">
            {error}
          </p>
        ) : null}
        {!isLoggedIn ? (
          <p className="text-sm text-muted">Sign in to track these bets.</p>
        ) : incomplete.length ? (
          <p className="text-sm text-muted">
            {incomplete.length} {incomplete.length === 1 ? "selection needs" : "selections need"} a
            line.
          </p>
        ) : null}
        <Button className="w-full" size="lg" disabled={!canSubmit} loading={submitting} onClick={onSubmit}>
          Track {count} {count === 1 ? "bet" : "bets"}
        </Button>
      </div>
    </div>
  );
}
