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
import PlayerAvatar from "../data/PlayerAvatar.jsx";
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
import { marketLabel, statIcon } from "../../design/icons.js";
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

  const Icon = statIcon(selection.prop);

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
          <ConsistencyBadge consistency={consistency} compact className="mt-0.5" />
        </div>
        <div className="shrink-0 text-right">
          {numericLine == null && !isMoneyline(selection.prop) ? (
            <span className="text-2xs text-subtle">needs a line</span>
          ) : pending ? (
            <span className="skeleton inline-block h-5 w-10 rounded" aria-hidden="true" />
          ) : (
            <span className={cn("type-stat-md", pct == null ? "text-subtle" : "text-content")}
                  title={pct != null ? `${pct}% chance to hit` : undefined}>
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

      {isMoneyline(selection.prop) ? (
        <p className="mt-1.5 pl-[3.25rem] text-xs font-semibold text-content">To win</p>
      ) : <div className="mt-2.5 flex items-center justify-between gap-2 pl-[3.25rem]">
        <DirectionToggle size="sm" value={selection.direction} labels={directionLabels(selection.prop)}
                         onChange={(direction) => onChange(selection.key, { direction })} />
        {isYesNo(selection.prop) ? null : <div className="flex items-center gap-2">
          {custom ? (
            <button type="button" onClick={() => onChange(selection.key, { line: String(posted) })}
                    className="rounded bg-elevated px-1.5 text-2xs font-semibold text-muted hover:text-accent-text"
                    title={COPY.slip.customLineHint(posted)}>
              {COPY.slip.customLine}
            </button>
          ) : null}
          {fairLine != null && numericLine !== fairLine ? (
            <button type="button" onClick={() => onChange(selection.key, { line: String(fairLine) })}
                    className="tnum rounded px-1 text-2xs text-subtle hover:text-accent-text"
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
      <div className={cn("px-4 py-6 text-center", className)}>
        {confirmation ? (
          <p role="status" className="mb-2 text-sm font-medium text-positive">
            {confirmation}{" "}
            <Link to="/my-picks" onClick={onNavigate} className="text-accent-text hover:underline">{COPY.slip.viewMine}</Link>
          </p>
        ) : null}
        <p className="type-title">Your slip is empty</p>
        <p className="type-body mt-1">Tap + on any pick, or open a player, to add it here.</p>
      </div>
    );
  }

  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <div>
          <p className="type-overline">{COPY.slip.title}</p>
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
          <p className="text-sm text-muted">{COPY.slip.signIn}</p>
        ) : incomplete.length ? (
          <p className="text-sm text-muted">
            {incomplete.length} {incomplete.length === 1 ? "pick needs" : "picks need"} a line.
          </p>
        ) : null}
        <label className="flex items-center justify-between gap-3 text-sm text-muted">
          <span>Placed on</span>
          <select value={book} onChange={(e) => chooseBook(e.target.value)}
                  className="min-w-0 rounded-md border border-line bg-canvas px-2 py-1 text-sm text-content">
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
