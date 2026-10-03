// src/pages/BetHistoryPage.jsx

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertCircle, Check, ClipboardList, RefreshCw } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useResolveBets, useRestoreBets, useSlips } from "../hooks/useBets.js";
import BetCalendar from "../components/history/BetCalendar.jsx";
import { SlipItem } from "../components/history/SlipViews.jsx";
import { cn } from "../utils/cn.js";


const FILTERS = [
  { id: "all", label: "All" },
  { id: "PENDING", label: "Pending" },
  { id: "WON", label: "Won" },
  { id: "LOST", label: "Lost" },
];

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
  // Deletes are soft (undoable) - keep the last batch for an Undo button.
  const [deleted, setDeleted] = useState(null);
  const restore = useRestoreBets();
  const renderSlip = (slip) => (
    <SlipItem key={slip.slip_id ?? `b${slip.bets[0].id}`} slip={slip} onDeleted={setDeleted} />
  );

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

      {deleted?.length ? (
        <div role="status" className="flex items-center justify-between gap-3 rounded-lg border border-line bg-surface px-4 py-2 text-sm">
          <span className="text-muted">Deleted {deleted.length} {deleted.length === 1 ? "bet" : "bets"}.</span>
          <button type="button" className="font-semibold text-accent-text hover:underline"
                  onClick={async () => { await restore.mutateAsync(deleted); setDeleted(null); }}>
            Undo
          </button>
        </div>
      ) : null}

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
