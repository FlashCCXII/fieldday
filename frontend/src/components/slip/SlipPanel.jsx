// src/components/slip/SlipPanel.jsx
//
// The bet slip's contents: rows, the expected-hits summary, and submit. The
// same panel renders in the desktop rail and the mobile sheet (SlipDock), so
// there is one slip, not two that can disagree.
//
// "Expected hits" is the SUM of the rows' probabilities. That's exact even
// when legs are correlated (linearity of expectation), which is why it's shown
// and a combined "all hit" percentage isn't: same-game legs are correlated,
// and multiplying their probabilities would misstate the chance.

import React, { useEffect, useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Minus, Plus, Trash2, X } from "lucide-react";

import Button from "../ui/Button.jsx";
import PlayerAvatar from "../data/PlayerAvatar.jsx";
import TeamBadge from "../data/TeamBadge.jsx";
import { DirectionToggle } from "../data/DirectionTag.jsx";
import { useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { useAuth } from "../../contexts/AuthContext.jsx";
import { useProjectionDetail } from "../../hooks/useProjections.js";
import { useSubmitSlip } from "../../hooks/useSubmitSlip.js";
import { marketLabel, statIcon } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";
import { selectionHref, useExpectedHits } from "./slipUtils.js";

function useRowProbability(selection) {
  const numericLine =
    selection.line !== "" && !Number.isNaN(Number(selection.line)) ? Number(selection.line) : null;
  const detail = useProjectionDetail({
    league: selection.league,
    // Team rows price as teams. (This was hardcoded "player" until Sept 2026,
    // which priced team selections against a player with the same id.)
    mode: selection.kind === "team" ? "team" : "player",
    subject: { id: selection.subjectId },
    opponent: { id: selection.opponentTeamId },
    isHome: selection.isHome,
    propType: selection.prop,
    line: numericLine,
    direction: selection.direction,
  });
  return {
    numericLine,
    pending: numericLine != null && detail.isPending,
    pct: detail.data?.likelihood?.percentage ?? null,
  };
}

function SlipRow({ selection, onChange, onRemove, onOpen, onProbability }) {
  const { numericLine, pending, pct } = useRowProbability(selection);
  const reported = numericLine == null ? null : pct;
  // Report upwards for the expected-hits total. In an effect, not during
  // render: updating the parent mid-render is a React error.
  useEffect(() => {
    onProbability(selection.key, reported);
  }, [selection.key, reported, onProbability]);

  const Icon = statIcon(selection.prop);
  const step = (delta) => {
    const next = (numericLine ?? 0) + delta;
    onChange(selection.key, { line: String(Math.max(0, Math.round(next * 2) / 2)) });
  };

  return (
    <li className="border-t border-line px-4 py-3 first:border-t-0">
      <div className="flex items-start gap-3">
        <button type="button" onClick={() => onOpen(selection)} className="shrink-0 rounded-full"
                aria-label={`Open ${selection.subjectName}`}>
          {selection.kind === "team" ? (
            <TeamBadge brand={selection.teamBrand} abbr={selection.teamAbbr} size="md" />
          ) : (
            <PlayerAvatar name={selection.subjectName} headshotUrl={selection.headshotUrl}
                          teamColor={selection.teamColor} size="md" />
          )}
        </button>
        <div className="min-w-0 flex-1">
          <button type="button" onClick={() => onOpen(selection)}
                  className="type-title block max-w-full truncate text-left hover:text-accent-text">
            {selection.subjectName}
          </button>
          <p className="mt-0.5 flex items-center gap-1 truncate text-xs text-muted">
            <Icon className="h-3 w-3 shrink-0 text-subtle" aria-hidden="true" />
            {marketLabel(selection.prop)}
          </p>
          {selection.matchupLabel ? (
            <p className="mt-0.5 truncate text-2xs text-subtle">{selection.matchupLabel}</p>
          ) : null}
        </div>
        <div className="shrink-0 text-right">
          {numericLine == null ? (
            <span className="text-2xs text-subtle">needs a line</span>
          ) : pending ? (
            <span className="skeleton inline-block h-5 w-10 rounded" aria-hidden="true" />
          ) : (
            <span className={cn("type-stat-md", pct == null ? "text-subtle" : "text-content")}
                  title={pct != null ? `Model gives this pick a ${pct}% chance` : undefined}>
              {pct ?? "—"}
              {pct != null ? <span className="text-xs text-subtle">%</span> : null}
            </span>
          )}
        </div>
        <button type="button" onClick={() => onRemove(selection.key)}
                aria-label={`Remove ${selection.subjectName} ${marketLabel(selection.prop)}`}
                className="-mr-1 rounded-md p-1 text-subtle hover:bg-elevated hover:text-negative">
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="mt-2.5 flex items-center justify-between gap-2 pl-[3.25rem]">
        <DirectionToggle size="sm" value={selection.direction}
                         onChange={(direction) => onChange(selection.key, { direction })} />
        <div className="flex items-center rounded-lg border border-line bg-canvas">
          <button type="button" onClick={() => step(-0.5)} aria-label="Lower the line by half a point"
                  className="rounded-l-lg p-1.5 text-subtle hover:bg-elevated hover:text-content">
            <Minus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <label htmlFor={`line-${selection.key}`} className="sr-only">
            Line for {selection.subjectName} {marketLabel(selection.prop)}
          </label>
          <input
            id={`line-${selection.key}`}
            type="number"
            step="0.5"
            inputMode="decimal"
            value={selection.line}
            placeholder="Line"
            aria-invalid={numericLine == null || undefined}
            onChange={(e) => onChange(selection.key, { line: e.target.value })}
            className={cn("tnum h-7 w-16 border-x border-line bg-transparent text-center text-sm font-semibold text-content",
                          "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                          numericLine == null && "text-negative")}
          />
          <button type="button" onClick={() => step(0.5)} aria-label="Raise the line by half a point"
                  className="rounded-r-lg p-1.5 text-subtle hover:bg-elevated hover:text-content">
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    </li>
  );
}

export default function SlipPanel({ onNavigate, className }) {
  const slip = useBetSlip();
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();
  const { submit, submitting, error, confirmation, incomplete } = useSubmitSlip();
  const [probs, report] = useExpectedHits();

  const expected = useMemo(() => {
    const vals = slip.list.map((s) => probs[s.key]).filter((v) => v != null);
    return { sum: vals.reduce((a, v) => a + v / 100, 0), known: vals.length };
  }, [probs, slip.list]);

  const open = (selection) => {
    onNavigate?.();
    navigate(selectionHref(selection));
  };

  if (!slip.count) {
    return (
      <div className={cn("px-4 py-6 text-center", className)}>
        {confirmation ? (
          <p role="status" className="mb-2 text-sm font-medium text-positive">
            {confirmation}{" "}
            <Link to="/history" onClick={onNavigate} className="text-accent-text hover:underline">View history</Link>
          </p>
        ) : null}
        <p className="type-title">Your slip is empty</p>
        <p className="type-body mt-1">Tap a market on any player to add it here. Picks from different games stay together.</p>
      </div>
    );
  }

  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <div>
          <p className="type-overline">Bet slip</p>
          <p className="tnum mt-0.5 text-sm text-muted">
            <span className="font-semibold text-content">{slip.count}</span>{" "}
            {slip.count === 1 ? "pick" : "picks"}
            {expected.known ? (
              <>
                {" · "}
                <span className="font-semibold text-content">{expected.sum.toFixed(1)}</span> expected{" "}
                {expected.sum.toFixed(1) === "1.0" ? "hit" : "hits"}
                {expected.known < slip.count ? <span className="text-subtle"> (so far)</span> : null}
              </>
            ) : null}
          </p>
        </div>
        <button type="button" onClick={slip.clear}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-subtle hover:bg-elevated hover:text-content">
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          Clear
        </button>
      </div>

      <ul className="min-h-0 flex-1 overflow-y-auto border-t border-line">
        {slip.list.map((s) => (
          <SlipRow key={s.key} selection={s} onChange={slip.update} onRemove={slip.remove}
                   onOpen={open} onProbability={report} />
        ))}
      </ul>

      <div className="space-y-2 border-t border-line px-4 py-3">
        {error ? <p role="alert" className="text-sm text-negative">{error}</p> : null}
        {!isAuthenticated ? (
          <p className="text-sm text-muted">Sign in to track these bets.</p>
        ) : incomplete.length ? (
          <p className="text-sm text-muted">
            {incomplete.length} {incomplete.length === 1 ? "pick needs" : "picks need"} a line.
          </p>
        ) : null}
        <Button className="w-full" size="lg" loading={submitting}
                disabled={!isAuthenticated || incomplete.length > 0 || submitting} onClick={submit}>
          Track {slip.count} {slip.count === 1 ? "bet" : "bets"}
        </Button>
      </div>
    </div>
  );
}
