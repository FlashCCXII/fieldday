// src/pages/BetHistoryPage.jsx

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertCircle, Check, ChevronDown, ClipboardList, Layers, RefreshCw } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import PlayerAvatar from "../components/data/PlayerAvatar.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import StatusBadge from "../components/data/StatusBadge.jsx";
import DirectionTag from "../components/data/DirectionTag.jsx";
import { bookFromMargin, directionLabels, formatBookSpread, isMoneyline, isSpread } from "../utils/spread.js";
import SportIcon from "../components/brand/SportIcon.jsx";
import { marketLabel, statIcon } from "../design/icons.js";
import { formatDay } from "../utils/games.js";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useResolveBets, useSlips, useUpdateBetStatus } from "../hooks/useBets.js";
import BetCalendar from "../components/history/BetCalendar.jsx";
import { cn } from "../utils/cn.js";

const BOOKS = { prizepicks: "PrizePicks", underdog: "Underdog", pick6: "DK Pick6", dabble_us_dfs: "Dabble",
  draftkings: "DraftKings", fanduel: "FanDuel", betmgm: "BetMGM", williamhill_us: "Caesars" };

const FILTERS = [
  { id: "all", label: "All" },
  { id: "PENDING", label: "Pending" },
  { id: "WON", label: "Won" },
  { id: "LOST", label: "Lost" },
];

// Manual outcomes offered per bet. VOID covers postponements and DNPs; PENDING
// is the undo, for a status set by mistake.
const OVERRIDES = [
  { status: "WON", label: "Won", tone: "text-positive" },
  { status: "LOST", label: "Lost", tone: "text-negative" },
  { status: "PUSH", label: "Push", tone: "text-muted" },
  { status: "VOID", label: "Void", tone: "text-muted" },
];

function BetRow({ bet, nested = false }) {
  const [overriding, setOverriding] = useState(false);
  const updateStatus = useUpdateBetStatus();

  const settle = async (status) => {
    await updateStatus.mutateAsync({ id: bet.id, status });
    setOverriding(false);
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
                            line={isSpread(bet.prop_type) ? formatBookSpread(bookFromMargin(bet.line)) : bet.line}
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
              Our odds then: {Math.round(bet.model_p_hit)}%
              {bet.model_projection != null ? ` · projected ${bet.model_projection}` : ""}
              {bet.market_line != null ? ` · posted ${bet.market_line}${bet.market_book ? ` (${BOOKS[bet.market_book] ?? bet.market_book})` : ""}` : ""}
            </p>
          ) : null}
        </div>

        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <StatusBadge status={bet.status} />
          <button
            type="button"
            onClick={() => setOverriding((v) => !v)}
            aria-expanded={overriding}
            className="rounded text-2xs text-subtle hover:text-content"
          >
            {overriding ? "Cancel" : "Set result"}
          </button>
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
  const parts = [`${slip.legs} legs`];
  if (slip.won) parts.push(`${slip.won} won`);
  if (slip.lost) parts.push(`${slip.lost} lost`);
  if (slip.push) parts.push(`${slip.push} push`);
  if (slip.void) parts.push(`${slip.void} void`);
  if (slip.pending) parts.push(`${slip.pending} pending`);
  if (slip.result === "WON" && slip.legs_counted < slip.legs) {
    parts.push(`graded on ${slip.legs_counted} (pushes/voids drop out)`);
  }
  return parts.join(" · ");
}

function SlipGroup({ slip }) {
  // Open while anything is still to be decided; settled slips fold away.
  const [open, setOpen] = useState(slip.result === "PENDING");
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
        <ChevronDown className={cn("h-4 w-4 shrink-0 text-subtle transition-transform", open && "rotate-180")}
                     aria-hidden="true" />
      </button>
      {open ? (
        <ul className="border-t border-line">
          {slip.bets.map((bet) => <BetRow key={bet.id} bet={bet} nested />)}
        </ul>
      ) : null}
    </li>
  );
}

function renderSlip(slip) {
  return slip.legs > 1
    ? <SlipGroup key={slip.slip_id} slip={slip} />
    : <BetRow key={slip.bets[0].id} bet={slip.bets[0]} />;
}

function Record({ bets, slips }) {
  const { won, lost, push, pending } = useMemo(() => {
    const counts = { won: 0, lost: 0, push: 0, pending: 0 };
    for (const b of bets) {
      if (b.status === "WON") counts.won += 1;
      else if (b.status === "LOST") counts.lost += 1;
      else if (b.status === "PUSH") counts.push += 1;
      else if (b.status === "PENDING") counts.pending += 1;
      // VOID is deliberately excluded - a voided bet isn't a result.
    }
    return counts;
  }, [bets]);

  // Multi-leg slips only - a single is already counted in the leg record.
  const multi = (slips ?? []).filter((x) => x.legs > 1);
  const slipWon = multi.filter((x) => x.result === "WON").length;
  const slipLost = multi.filter((x) => x.result === "LOST").length;
  const slipRecord = slipWon + slipLost ? `${slipWon}–${slipLost}` : null;

  const decided = won + lost;
  const hitRate = decided ? Math.round((won / decided) * 100) : null;

  return (
    <div className="tnum flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
      <span className="type-stat-lg text-content">
        {won}–{lost}
        {push ? <span className="text-subtle">–{push}</span> : null}
      </span>
      {hitRate != null ? <span className="text-muted">{hitRate}% hit rate</span> : null}
      {pending ? <span className="text-subtle">{pending} pending</span> : null}
      {slipRecord ? <span className="text-muted">Slips {slipRecord}</span> : null}
    </div>
  );
}

export default function BetHistoryPage() {
  const [filter, setFilter] = useState("all");
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "calendar" ? "calendar" : "list";
  const setView = (v) => {
    const next = new URLSearchParams(params);
    if (v === "calendar") next.set("view", "calendar"); else next.delete("view");
    setParams(next, { replace: true });
  };
  const { data: slips, isLoading, isError, error, refetch } = useSlips();
  const bets = useMemo(() => (slips ?? []).flatMap((x) => x.bets), [slips]);
  const resolve = useResolveBets();
  const [resolveMessage, setResolveMessage] = useState(null);

  // Filters apply to the SLIP result - a slip is one unit. A single is a
  // one-leg slip, so its result is its own status.
  const visible = useMemo(
    () => (filter === "all" ? slips ?? [] : (slips ?? []).filter((x) => x.result === filter)),
    [slips, filter]
  );

  // Settle on arrival, once per visit, when anything is pending. The daily
  // refresh already sweeps every user's bets after the box scores land; this
  // covers the gap between that sweep and opening the screen, and links older
  // bets that were tracked without a game. Idempotent server-side, so a
  // pointless call costs one request and changes nothing.
  const autoResolved = useRef(false);
  const hasPending = (bets ?? []).some((b) => b.status === "PENDING");
  useEffect(() => {
    if (autoResolved.current || !hasPending) return;
    autoResolved.current = true;
    resolve.mutate(undefined, {
      onSuccess: (result) => {
        if (result?.settled) {
          setResolveMessage(`Settled ${result.settled} since your last visit.`);
        }
      },
    });
  }, [hasPending, resolve]);

  const handleResolve = async () => {
    setResolveMessage(null);
    try {
      const result = await resolve.mutateAsync();
      setResolveMessage(
        result.settled
          ? `Settled ${result.settled} of ${result.checked} pending.`
          : result.checked
            ? "No results yet."
            : "Nothing pending."
      );
    } catch (err) {
      setResolveMessage(err.message || "Couldn't check results.");
    }
  };

  if (isLoading) {
    return (
      <Card>
        <CardBody className="space-y-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="skeleton h-16" />
          ))}
        </CardBody>
      </Card>
    );
  }

  // Previously a failed fetch rendered the same "you haven't tracked any bets"
  // message as a genuinely empty list, hiding real errors.
  if (isError) {
    return (
      <Card>
        <EmptyState
          icon={AlertCircle}
          tone="negative"
          title="Couldn't load your bets"
          description={error?.message}
          action={
            <Button variant="secondary" size="sm" onClick={() => refetch()}>
              Retry
            </Button>
          }
        />
      </Card>
    );
  }

  if (!bets?.length) {
    return (
      <Card>
        <EmptyState
          icon={ClipboardList}
          title="No tracked bets yet"
          description="Add picks from any game and they'll show up here."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-3">
      <PageHeader title="Bet history" subtitle="Bets settle automatically the morning after each game." className="mb-3" />
      <Card>
        <CardBody className="flex flex-wrap items-center justify-between gap-3 py-3">
          <Record bets={bets} slips={slips} />
          <Button
            variant="secondary"
            size="sm"
            onClick={handleResolve}
            loading={resolve.isPending}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Check results
          </Button>
        </CardBody>
      </Card>

      {resolveMessage ? (
        <p role="status" className="px-1 text-sm text-muted">
          {resolveMessage}
        </p>
      ) : null}

      <div role="radiogroup" aria-label="View" className="flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
        {[["list", "List"], ["calendar", "Calendar"]].map(([id, label]) => (
          <button key={id} type="button" role="radio" aria-checked={view === id} onClick={() => setView(id)}
                  className={cn("flex-1 rounded-md py-1.5 text-sm font-medium transition-colors",
                    view === id ? "bg-accent text-accent-fg" : "text-muted hover:bg-elevated hover:text-content")}>
            {label}
          </button>
        ))}
      </div>

      {view === "calendar" ? (
        <BetCalendar slips={slips} renderSlip={renderSlip} />
      ) : <>
      <div role="tablist" aria-label="Filter bets" className="flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
        {FILTERS.map(({ id, label }) => (
          <button
            key={id}
            role="tab"
            type="button"
            aria-selected={filter === id}
            onClick={() => setFilter(id)}
            className={cn(
              "flex-1 rounded-md py-1.5 text-sm font-medium transition-colors",
              filter === id
                ? "bg-accent text-accent-fg"
                : "text-muted hover:bg-elevated hover:text-content"
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <Card>
        {visible.length ? (
          <ul>
            {visible.map(renderSlip)}
          </ul>
        ) : (
          <EmptyState
            icon={Check}
            title={`No ${filter.toLowerCase()} bets`}
            description="Nothing in this category right now."
          />
        )}
      </Card>
      </>}
    </div>
  );
}
