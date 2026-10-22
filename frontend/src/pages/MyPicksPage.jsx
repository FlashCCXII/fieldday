// src/pages/MyPicksPage.jsx - /my-picks (items 12, 23c, 23d).
//
// The question this screen answers: "How did my picks do?" The calendar is
// the default (each day's net result, tap a day for its slips); the history
// list is one tap away. Which one opens is a setting stored on the user
// (Settings > Display), and the toggle here writes that same setting.

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertCircle, Check, ClipboardList, RefreshCw } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useResolveBets, useRestoreBets, useSlips } from "../hooks/useBets.js";
import { useUserSettings } from "../hooks/useUserSettings.js";
import BetCalendar from "../components/history/BetCalendar.jsx";
import { SlipItem } from "../components/history/SlipViews.jsx";
import { ComparePanel, RecordLine } from "../components/picks/PickRecord.jsx";
import { pickStats } from "../utils/pickStats.js";
import { COPY } from "../copy/index.js";
import { cn } from "../utils/cn.js";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "PENDING", label: "Pending" },
  { id: "WON", label: "Won" },
  { id: "LOST", label: "Lost" },
];

export default function MyPicksPage() {
  const [filter, setFilter] = useState("all");
  const [params] = useSearchParams();
  const { settings, update } = useUserSettings();
  // ?view= (old links) wins for this visit; otherwise the saved preference.
  const view = params.get("view") === "list" || params.get("view") === "calendar"
    ? params.get("view") : settings.default_picks_view;
  const setView = (v) => update({ default_picks_view: v });
  const { data: slips, isLoading, isError, error, refetch } = useSlips();
  const bets = useMemo(() => (slips ?? []).flatMap((x) => x.bets), [slips]);
  const stats = useMemo(() => pickStats(bets), [bets]);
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

  // A failed fetch is an error, not an empty list.
  if (isError) {
    return (
      <Card>
        <EmptyState
          icon={AlertCircle}
          tone="negative"
          title={COPY.picks.loadFailed}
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
          title={COPY.picks.empty}
          description={COPY.picks.emptyHint}
        />
      </Card>
    );
  }

  return (
    <div className="space-y-3">
      <PageHeader title={COPY.picks.title} className="mb-3" />
      <Card>
        <CardBody className="space-y-2 py-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
          <RecordLine stats={stats} />
          <Button
            variant="secondary"
            size="sm"
            onClick={handleResolve}
            loading={resolve.isPending}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Check results
          </Button>
          </div>
          <ComparePanel stats={stats} />
          <p className="text-2xs text-subtle">{COPY.picks.settleNote}</p>
        </CardBody>
      </Card>

      {deleted?.length ? (
        <div role="status" className="flex items-center justify-between gap-3 rounded-lg border border-line bg-surface px-4 py-2 text-sm">
          <span className="text-muted">{COPY.picks.deleted(deleted.length)}</span>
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
        {[["calendar", COPY.picks.calendar], ["list", COPY.picks.history]].map(([id, label]) => (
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
      <div role="tablist" aria-label={COPY.picks.filterLabel} className="flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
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
            title={COPY.picks.noneIn(filter.toLowerCase())}
            description={COPY.picks.noneInHint}
          />
        )}
      </Card>
      </>}
    </div>
  );
}
