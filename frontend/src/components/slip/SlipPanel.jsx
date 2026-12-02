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

import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Trash2, X } from "lucide-react";

import Button from "../ui/Button.jsx";
import TeamBadge from "../data/TeamBadge.jsx";
import { DirectionToggle } from "../data/DirectionTag.jsx";
import { useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { useAuth } from "../../contexts/AuthContext.jsx";
import { usePricedLine } from "../../hooks/useProjections.js";
import LineStepper from "../data/LineStepper.jsx";
import ConsistencyBadge from "../data/ConsistencyBadge.jsx";
import { directionLabels, isMoneyline, isYesNo } from "../../utils/spread.js";
import { PLACED_BOOKS, preferredBook, rememberBook } from "../../utils/books.js";
import { useSubmitSlip } from "../../hooks/useSubmitSlip.js";
import { marketLabel } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";
import { selectionHref, useExpectedHits } from "./slipUtils.js";
import { COPY } from "../../copy/index.js";

function useRowProbability(selection) {
  // Same hook as the overlay, so a row and the overlay can't disagree, and
  // stepping a row's line is a ladder lookup rather than a request per click.
  const priced = usePricedLine({
    league: selection.league,
    // Team rows price as teams. (This was hardcoded "player" until Sept 2026,
    // which priced team selections against a player with the same id.)
    mode: selection.kind === "team" ? "team" : "player",
    subject: { id: selection.subjectId },
    opponent: { id: selection.opponentTeamId },
    isHome: selection.isHome,
    propType: selection.prop,
    line: selection.line,
    direction: selection.direction,
    gameId: selection.gameId,
  });
  return {
    numericLine: priced.numericLine,
    pending: priced.pending,
    pct: priced.pct,
    ladder: priced.ladder,
    fairLine: priced.fairLine,
    // The line a book/app posted, if any: a different line is a custom one.
    posted: priced.postedLines?.[0]?.line ?? selection.postedLine ?? null,
    consistency: priced.fresh ? priced.data?.consistency ?? null : null,
  };
}

function SlipRow({ selection, onChange, onRemove, onOpen, onProbability }) {
  const { numericLine, pending, pct, ladder, fairLine, posted, consistency } = useRowProbability(selection);
  const custom = posted != null && numericLine != null && numericLine !== Number(posted);
  const reported = numericLine == null && !isMoneyline(selection.prop) ? null : pct;
  // Report upwards for the expected-hits total. In an effect, not during
  // render: updating the parent mid-render is a React error.
  useEffect(() => {
    onProbability(selection.key, reported);
  }, [selection.key, reported, onProbability]);

  return (
    <li className="border-t border-line px-4 py-3 first:border-t-0">
      <div className="flex items-start gap-3">
        <button type="button" onClick={() => onOpen(selection)} className="mt-0.5 w-9 shrink-0"
                aria-label={`Open ${selection.subjectName}`}>
          <TeamBadge brand={selection.kind === "team" ? selection.teamBrand
                       : selection.teamColor ? { abbr: selection.teamAbbr, color: selection.teamColor } : null}
                     abbr={selection.teamAbbr} size="sm" />
        </button>
        <div className="min-w-0 flex-1">
          <button type="button" onClick={() => onOpen(selection)}
                  className="type-row block max-w-full truncate text-left hover:underline">
            {selection.subjectName}
          </button>
          <p className="type-table mt-0.5 truncate">{marketLabel(selection.prop)}</p>
          {selection.matchupLabel ? (
            <p className="type-agate mt-0.5 truncate">{selection.matchupLabel}</p>
          ) : null}
          <ConsistencyBadge consistency={consistency} compact className="mt-0.5" />
        </div>
        <div className="shrink-0 text-right">
          {numericLine == null && !isMoneyline(selection.prop) ? (
            <span className="type-agate">needs a line</span>
          ) : pending ? (
            <span className="skeleton inline-block h-5 w-10 rounded" aria-hidden="true" />
          ) : (
            <span className={cn("font-mono text-xl font-semibold tnum", pct == null ? "text-subtle" : "text-content")}
                  title={pct != null ? `${pct}% chance to hit` : undefined}>
              {pct ?? "—"}
              {pct != null ? <span className="text-sm text-subtle">%</span> : null}
            </span>
          )}
        </div>
        <button type="button" onClick={() => onRemove(selection.key)}
                aria-label={`Remove ${selection.subjectName} ${marketLabel(selection.prop)}`}
                className="-mr-2 -mt-2 inline-flex h-11 w-11 shrink-0 items-center justify-center rounded text-subtle hover:bg-elevated hover:text-negative">
          <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
        </button>
      </div>

      {isMoneyline(selection.prop) ? (
        <p className="mt-1.5 pl-12 text-sm font-semibold text-content">To win</p>
      ) : <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 pl-12">
        <DirectionToggle size="sm" value={selection.direction} labels={directionLabels(selection.prop)}
                         onChange={(direction) => onChange(selection.key, { direction })} />
        {isYesNo(selection.prop) ? null : <div className="flex items-center gap-2">
          {custom ? (
            <button type="button" onClick={() => onChange(selection.key, { line: String(posted) })}
                    className="text-xs font-semibold text-accent-text hover:underline"
                    title={COPY.slip.customLineHint(posted)}>
              {COPY.slip.customLine}
            </button>
          ) : null}
          {fairLine != null && numericLine !== fairLine ? (
            <button type="button" onClick={() => onChange(selection.key, { line: String(fairLine) })}
                    className="font-mono text-xs text-accent-text hover:underline"
                    title="Our 50/50 line">
              fair {selection.prop === "SPREAD" && fairLine > 0 ? `+${fairLine}` : fairLine}
            </button>
          ) : null}
          <LineStepper
            id={`line-${selection.key}`}
            label={`Line for ${selection.subjectName} ${marketLabel(selection.prop)}`}
            size="sm"
            value={selection.line}
            onChange={(line) => onChange(selection.key, { line })}
            ladder={ladder}
            allowNegative={selection.prop === "SPREAD"}
            invalid={numericLine == null}
          />
        </div>}
      </div>}
    </li>
  );
}

export default function SlipPanel({ onNavigate, className }) {
  const slip = useBetSlip();
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();
  // Where it was placed: remembered, so the next slip is still one tap.
  const [book, setBook] = useState(preferredBook);
  const chooseBook = (b) => { setBook(b); rememberBook(b); };
  const { submit, submitting, error, confirmation, incomplete } = useSubmitSlip({ book });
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
      <div className={cn("px-4 py-6", className)}>
        {confirmation ? (
          <p role="status" className="mb-3 text-[0.9375rem] font-semibold text-positive">
            {confirmation}{" "}
            <Link to="/my-picks" onClick={onNavigate} className="text-accent-text hover:underline">{COPY.slip.viewMine}</Link>
          </p>
        ) : null}
        <p className="type-row">{COPY.slip.empty}</p>
        <p className="type-body mt-1 text-sm">{COPY.slip.emptyHint}</p>
      </div>
    );
  }

  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="flex items-center justify-between gap-3 border-b-[1.5px] border-line-strong px-4 py-3">
        <div>
          <h2 className="type-section">{COPY.slip.title}</h2>
          <p className="mt-0.5 flex flex-wrap gap-x-3 text-sm text-muted">
            <span><span className="font-mono font-semibold tnum text-content">{slip.count}</span>{" "}
            {slip.count === 1 ? "pick" : "picks"}</span>
            {expected.known ? (
              <span>
                <span className="font-mono font-semibold tnum text-content">{expected.sum.toFixed(1)}</span> expected{" "}
                {expected.sum.toFixed(1) === "1.0" ? "hit" : "hits"}
                {expected.known < slip.count ? <span className="text-subtle"> (so far)</span> : null}
              </span>
            ) : null}
          </p>
        </div>
        <button type="button" onClick={slip.clear}
                className="inline-flex min-h-11 items-center gap-1 rounded px-2 text-sm font-semibold text-muted hover:bg-elevated hover:text-content">
          <Trash2 className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          Clear
        </button>
      </div>

      <ul className="min-h-0 flex-1 overflow-y-auto">
        {slip.list.map((s) => (
          <SlipRow key={s.key} selection={s} onChange={slip.update} onRemove={slip.remove}
                   onOpen={open} onProbability={report} />
        ))}
      </ul>

      <div className="space-y-3 border-t-[1.5px] border-line-strong px-4 py-3">
        {error ? <p role="alert" className="text-sm text-negative">{error}</p> : null}
        {!isAuthenticated ? (
          <p className="text-sm text-muted">{COPY.slip.signIn}</p>
        ) : incomplete.length ? (
          <p className="text-sm text-muted">
            {incomplete.length} {incomplete.length === 1 ? "pick needs" : "picks need"} a line.
          </p>
        ) : null}
        <label className="flex items-center justify-between gap-3 text-sm text-muted">
          <span>Placed on</span>
          <select value={book} onChange={(e) => chooseBook(e.target.value)}
                  className="min-h-11 min-w-0 rounded border border-content bg-canvas px-2 text-base text-content">
            <option value="">Not saying</option>
            {PLACED_BOOKS.map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
        </label>
        <Button className="w-full" size="lg" loading={submitting}
                disabled={!isAuthenticated || incomplete.length > 0 || submitting} onClick={submit}>
          Save {slip.count} {slip.count === 1 ? "pick" : "picks"}
        </Button>
      </div>
    </div>
  );
}
