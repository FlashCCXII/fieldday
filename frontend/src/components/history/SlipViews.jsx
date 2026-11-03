// src/components/history/SlipViews.jsx
//
// One bet and one slip, as bet history draws them - shared by your own
// history (editable: set result, delete) and other people's profiles
// (readOnly, with a copy action). Slip result rule: backend core/slips.py.

import React, { useState } from "react";
import { ChevronDown, Layers, Trash2 } from "lucide-react";

import PlayerAvatar from "../data/PlayerAvatar.jsx";
import TeamBadge from "../data/TeamBadge.jsx";
import StatusBadge from "../data/StatusBadge.jsx";
import DirectionTag from "../data/DirectionTag.jsx";
import SportIcon from "../brand/SportIcon.jsx";
import AvailabilityTag from "../data/AvailabilityTag.jsx";
import { tone } from "../../utils/availability.js";
import { bookFromMargin, directionLabels, formatBookSpread, isMoneyline, isSpread, isYesNo } from "../../utils/spread.js";
import { marketLabel, statIcon } from "../../design/icons.js";
import { formatDay } from "../../utils/games.js";
import { bookName } from "../../utils/books.js";
import { useDeleteBet, useDeleteSlip, useUpdateBetStatus } from "../../hooks/useBets.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

// Manual outcomes offered per bet. VOID covers postponements and DNPs; PENDING
// is the undo, for a status set by mistake.
const OVERRIDES = [
  { status: "WON", label: "Won", tone: "text-positive" },
  { status: "LOST", label: "Lost", tone: "text-negative" },
  { status: "PUSH", label: "Push", tone: "text-muted" },
  { status: "VOID", label: "Void", tone: "text-muted" },
];

export function BetRow({ bet, nested = false, readOnly = false, onDeleted, actions }) {
  const [overriding, setOverriding] = useState(false);
  const updateStatus = useUpdateBetStatus();

  const settle = async (status) => {
    await updateStatus.mutateAsync({ id: bet.id, status });
    setOverriding(false);
  };
  const deleting = useDeleteBet();
  const removeBet = async () => {
    if (!window.confirm(COPY.picks.deleteConfirm)) return;
    const res = await deleting.mutateAsync(bet.id);
    onDeleted?.(res?.deleted ?? [bet.id]);
  };

  const StatIcon = statIcon(bet.prop_type);
  return (
    <li className={cn("border-t border-line px-4 py-3.5 first:border-t-0 sm:px-5", nested && "bg-canvas/40 sm:pl-8")}>
      <div className="flex items-start gap-3">
        {bet.player_name ? (
          <PlayerAvatar name={bet.player_name} headshotUrl={bet.headshot_url}
                        teamColor={bet.team_brand?.color} size="md" />
        ) : (
          <TeamBadge brand={bet.team_brand} abbr={bet.team_brand?.abbr} size="md" />
        )}

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <p className="type-title truncate">{bet.player_name || bet.team_name || "Unknown"}</p>
            {/* The sport as a glyph: team names alone used to be the only cue,
                and they were being resolved from the wrong league. */}
            <SportIcon league={bet.league ?? bet.sport} size={14} className="shrink-0 text-subtle" />
          </div>
          {bet.status === "PENDING" && bet.player_status ? (
            <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
              <AvailabilityTag status={bet.player_status} />
              {tone(bet.player_status) === "out" ? COPY.availability.slipOut : COPY.availability.slipWaiting}
            </p>
          ) : null}
          <p className="mt-0.5 flex items-center gap-1 text-sm text-muted">
            <StatIcon className="h-3.5 w-3.5 shrink-0 text-subtle" aria-hidden="true" />
            <span className="truncate">{marketLabel(bet.prop_type)}</span>
          </p>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            {/* Stored spreads are margins; show them the way a book quotes them. */}
            {isMoneyline(bet.prop_type) ? (
              <span className="rounded-md bg-elevated px-1.5 py-0.5 text-xs font-semibold text-content">To win</span>
            ) : (
              <DirectionTag direction={bet.direction}
                            line={isSpread(bet.prop_type) ? formatBookSpread(bookFromMargin(bet.line))
                                  : isYesNo(bet.prop_type) ? null : bet.line}
                            labels={directionLabels(bet.prop_type)} />
            )}
            {bet.actual_value != null ? (
              <span className="tnum text-sm text-content">
                <span className="text-subtle">→</span> {bet.actual_value}
              </span>
            ) : null}
          </div>
          <p className="mt-1.5 truncate text-xs text-subtle">
            {bet.is_home ? "vs" : "@"} {bet.opponent_name || "—"}
            {bet.game_date ? ` · ${formatDay(bet.game_date, true)}` : ""}
            {bet.placed_book ? ` · ${bet.placed_book}` : ""}
            {bet.settled_by === "manual" ? " · set manually" : ""}
            {/* Say when the game was MATCHED rather than chosen, so a wrong
                match is noticeable and can be overridden below. */}
            {bet.game_link_source?.startsWith("inferred") ? "" : ""}
          </p>
          {/* What the model said WHEN THE BET WAS PLACED, stored server-side
              at the time. Not recomputed: today's number would be a different
              model's opinion. Absent on bets from before snapshots existed. */}
          {bet.model_p_hit != null ? (
            <p className="tnum mt-0.5 text-2xs text-muted">
              {COPY.picks.ourChanceThen(Math.round(bet.model_p_hit))}
              {bet.model_projection != null ? ` · projected ${bet.model_projection}` : ""}
              {bet.market_line != null ? ` · posted ${bet.market_line}${bet.market_book ? ` (${bookName(bet.market_book)})` : ""}` : ""}
            </p>
          ) : null}
        </div>

        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <StatusBadge status={bet.status} />
          {actions}
          {readOnly ? null : (
          <button
            type="button"
            onClick={() => setOverriding((v) => !v)}
            aria-expanded={overriding}
            className="rounded text-2xs text-subtle hover:text-content"
          >
            {overriding ? "Cancel" : "Edit"}
          </button>
          )}
        </div>
      </div>

      {overriding ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-line pt-2.5">
          {OVERRIDES.map(({ status, label, tone }) => (
            <button
              key={status}
              type="button"
              disabled={updateStatus.isPending}
              onClick={() => settle(status)}
              className={cn(
                "rounded-md border border-line bg-canvas px-2 py-1 text-2xs font-medium",
                "hover:border-line-strong disabled:opacity-50",
                tone
              )}
            >
              {label}
            </button>
          ))}
          <button
            type="button"
            disabled={deleting.isPending}
            onClick={removeBet}
            className="ml-auto inline-flex items-center gap-1 rounded-md px-2 py-1 text-2xs text-negative hover:bg-negative/10 disabled:opacity-50"
          >
            <Trash2 className="h-3 w-3" aria-hidden="true" /> {nested ? "Delete pick" : "Delete"}
          </button>
          {bet.status !== "PENDING" ? (
            <button
              type="button"
              disabled={updateStatus.isPending}
              onClick={() => settle("PENDING")}
              className="rounded-md px-2 py-1 text-2xs text-subtle hover:text-content disabled:opacity-50"
            >
              Reset to pending
            </button>
          ) : null}
          {!bet.auto_resolvable ? (
            <span className="text-2xs text-subtle">
              Set this one yourself - it can't settle automatically.
            </span>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

// One line saying how the slip result was reached - the rule lives in
// backend core/slips.py; this only describes the counts it returns.
function slipSummary(slip) {
  const parts = [`${slip.legs} picks`];
  if (slip.won) parts.push(`${slip.won} won`);
  if (slip.lost) parts.push(`${slip.lost} lost`);
  if (slip.push) parts.push(`${slip.push} push`);
  if (slip.void) parts.push(`${slip.void} void`);
  if (slip.pending) parts.push(`${slip.pending} pending`);
  if (slip.result === "WON" && slip.legs_counted < slip.legs) {
    parts.push(`counted ${slip.legs_counted} (ties and voids don't count)`);
  }
  return parts.join(" · ");
}

export function SlipGroup({ slip, readOnly = false, onDeleted, actions }) {
  // Open while anything is still to be decided; settled slips fold away.
  const [open, setOpen] = useState(slip.result === "PENDING");
  const deletingSlip = useDeleteSlip();
  const removeSlip = async () => {
    if (!window.confirm(`Delete this ${slip.legs}-pick slip from your history?`)) return;
    const res = await deletingSlip.mutateAsync(slip.slip_id);
    onDeleted?.(res?.deleted ?? slip.bets.map((b) => b.id));
  };
  const placed = slip.created_at
    ? new Date(slip.created_at).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })
    : null;
  return (
    <li className="border-t border-line first:border-t-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-elevated sm:px-5"
      >
        <Layers className="h-4 w-4 shrink-0 text-subtle" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="type-title">Slip{placed ? ` · ${placed}` : ""}</p>
          <p className="tnum truncate text-xs text-muted">{slipSummary(slip)}</p>
        </div>
        <StatusBadge status={slip.result} />
        {actions ? <span onClick={(e) => e.stopPropagation()}>{actions}</span> : null}
        <ChevronDown className={cn("h-4 w-4 shrink-0 text-subtle transition-transform", open && "rotate-180")}
                     aria-hidden="true" />
      </button>
      {open && !readOnly ? (
        <div className="flex justify-end border-t border-line bg-canvas/40 px-4 py-1.5 sm:px-5">
          <button type="button" disabled={deletingSlip.isPending} onClick={removeSlip}
                  className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-2xs text-negative hover:bg-negative/10 disabled:opacity-50">
            <Trash2 className="h-3 w-3" aria-hidden="true" /> Delete slip
          </button>
        </div>
      ) : null}
      {open ? (
        <ul className="border-t border-line">
          {slip.bets.map((bet) => <BetRow key={bet.id} bet={bet} nested readOnly={readOnly} onDeleted={onDeleted} />)}
        </ul>
      ) : null}
    </li>
  );
}



/** A slip, or a single bet when the slip has one leg. */
export function SlipItem({ slip, readOnly = false, onDeleted, actions }) {
  return slip.legs > 1
    ? <SlipGroup slip={slip} readOnly={readOnly} onDeleted={onDeleted} actions={actions} />
    : <BetRow bet={slip.bets[0]} readOnly={readOnly} onDeleted={onDeleted} actions={actions} />;
}
