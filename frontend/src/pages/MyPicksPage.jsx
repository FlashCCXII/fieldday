// src/pages/MyPicksPage.jsx - /my-picks (items 12, 23c, 23d).
//
// The question this screen answers: "How did my picks do?" The calendar is
// the default (each day's net result, tap a day for its slips); the history
// list is one tap away. Which one opens is a setting stored on the user
// (Settings > Display), and the toggle here writes that same setting.

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RefreshCw } from "lucide-react";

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
import { chipClass } from "../components/filters/chip.js";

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

  const header = <PageHeader title={COPY.picks.title} className="!mb-0" />;
  const tabs = (label, items, value, set, role = "tab") => (
    <div role={role === "tab" ? "tablist" : "radiogroup"} aria-label={label} className="flex gap-4 border-b border-line">
      {items.map(([id, text]) => (
        <button key={id} type="button" role={role}
                {...(role === "tab" ? { "aria-selected": value === id } : { "aria-checked": value === id })}
                onClick={() => set(id)} className={chipClass(value === id)}>
          {text}
        </button>
      ))}
    </div>
  );

  if (isLoading) {
    return (
      <div className="max-w-3xl space-y-6" aria-hidden="true">
        {header}
        <ul className="divide-y divide-line border-t-[1.5px] border-line-strong">
          {Array.from({ length: 4 }).map((_, i) => <li key={i} className="py-3"><div className="skeleton h-12" /></li>)}
        </ul>
      </div>
    );
  }

  // A failed fetch is an error, not an empty list.
  if (isError) {
    return (
      <div className="max-w-3xl space-y-6">
        {header}
        <EmptyState tone="negative" title={COPY.picks.loadFailed} description={error?.message}
                    action={<Button variant="secondary" size="sm" onClick={() => refetch()}>{COPY.gamesPage.tryAgain}</Button>} />
      </div>
    );
  }

  if (!bets?.length) {
    return (
      <div className="max-w-3xl space-y-6">
        {header}
        <EmptyState title={COPY.picks.empty} description={COPY.picks.emptyHint} />
      </div>
    );
  }

  return (
    <div className="max-w-3xl space-y-6">
      {header}
      {/* The record first, as the sheet's summary line. */}
      <section aria-label={COPY.picks.title} className="space-y-2 border-y-[1.5px] border-line-strong py-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <RecordLine stats={stats} className="text-base" />
          <Button variant="secondary" size="sm" onClick={handleResolve} loading={resolve.isPending}>
            <RefreshCw className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            {COPY.picks.checkResults}
          </Button>
        </div>
        <ComparePanel stats={stats} />
        <p className="type-agate">{COPY.picks.settleNote}</p>
      </section>

      {deleted?.length ? (
        <div role="status" className="flex items-center justify-between gap-3 border-y border-line py-2 text-[0.9375rem]">
          <span className="text-muted">{COPY.picks.deleted(deleted.length)}</span>
          <button type="button" className="inline-flex min-h-11 items-center font-semibold text-accent-text hover:underline"
                  onClick={async () => { await restore.mutateAsync(deleted); setDeleted(null); }}>
            {COPY.picks.undo}
          </button>
        </div>
      ) : null}

      {resolveMessage ? <p role="status" className="text-sm text-muted">{resolveMessage}</p> : null}

      {tabs("View", [["calendar", COPY.picks.calendar], ["list", COPY.picks.history]], view, setView, "radio")}

      {view === "calendar" ? (
        <BetCalendar slips={slips} renderSlip={renderSlip} />
      ) : (
        <div className="space-y-4">
          {tabs(COPY.picks.filterLabel, FILTERS.map(({ id, label }) => [id, label]), filter, setFilter)}
          {visible.length ? (
            <ul className="divide-y divide-line border-b border-line">{visible.map(renderSlip)}</ul>
          ) : (
            <EmptyState title={COPY.picks.noneIn(filter.toLowerCase())} description={COPY.picks.noneInHint} />
          )}
        </div>
      )}
    </div>
  );
}
