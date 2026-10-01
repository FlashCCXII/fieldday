// src/pages/TopPicksPage.jsx  (the "Picks" tab)
//
// The model's strongest disagreements with recent form, as cards.
//
// Two things this screen is careful NOT to claim:
//   1. It isn't an edge against a sportsbook. There's no odds feed, so the
//      line shown is the player's recent average - a stand-in for where a
//      book would post.
//   2. It isn't "highest confidence". Picks above 80% are withheld server-side
//      because the backtest found those buckets unreliable.
// Only props a book would plausibly list make it (core/top_picks.py): starters
// and main rotation, real line sizes, one pick per player.

import React from "react";
import { useSearchParams } from "react-router-dom";
import { AlertCircle, Info, TrendingUp } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PickCard from "../components/data/PickCard.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { useTopPicks } from "../hooks/useSchedule.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import SlateBoard from "../components/data/SlateBoard.jsx";
import { cn } from "../utils/cn.js";

// Player leagues get both views: the model's player picks, and the slate
// board every league has. ?view=board deep-links the second (Home uses it).
function ViewTabs({ view, onChange }) {
  return (
    <div role="tablist" aria-label="Picks view" className="mb-4 flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
      {[["picks", "Player picks"], ["board", "Slate board"]].map(([id, label]) => (
        <button key={id} role="tab" type="button" aria-selected={view === id} onClick={() => onChange(id)}
                className={cn("flex-1 rounded-md py-1.5 text-sm font-medium transition-colors",
                  view === id ? "bg-accent text-accent-fg" : "text-muted hover:bg-elevated hover:text-content")}>
          {label}
        </button>
      ))}
    </div>
  );
}

export default function TopPicksPage({ league }) {
  const { data, isLoading, isError, error, refetch, isFetching } = useTopPicks(league);
  const meta = useLeagueMeta(league);
  const picks = data || [];
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "board" ? "board" : "picks";
  const setView = (v) => {
    const next = new URLSearchParams(params);
    if (v === "board") next.set("view", "board"); else next.delete("view");
    setParams(next, { replace: true });
  };

  if (!meta.hasPlayers) {
    // Game-lines leagues (CFB) have no player props to rank; the slate board
    // sorts the week's games instead (components/data/SlateBoard.jsx).
    return (
      <div className="space-y-4">
        <PageHeader overline={meta.short_name} title="Slate board"
                    subtitle="The week's games sorted by upset chances, close spreads and totals - read off the posted lines." />
        <SlateBoard league={league} />
      </div>
    );
  }

  if (view === "board") {
    return (
      <div className="space-y-4">
        <PageHeader overline={meta.short_name} title="Slate board"
                    subtitle="The week's games sorted by upset chances, close spreads and totals - read off the posted lines." />
        <ViewTabs view={view} onChange={setView} />
        <SlateBoard league={league} />
      </div>
    );
  }

  return (
    <>
      <PageHeader
        overline={`${league.toUpperCase()}${picks[0]?.week != null ? ` · Week ${picks[0].week}` : ""}`}
        title="Top picks"
        subtitle="Where the model most disagrees with a player's recent form."
        actions={isFetching && !isLoading ? <span className="type-meta">Updating…</span> : null}
      />

      <ViewTabs view={view} onChange={setView} />

      <Card className="mb-5 flex gap-3 p-4">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-subtle" aria-hidden="true" />
        <div className="space-y-1 text-xs text-muted">
          <p>
            The lines here are recent averages, not posted prices, so these are not edges against a
            book. Open a player to see the lines PrizePicks and others have actually posted.
          </p>
          <p>
            Only players and lines a sportsbook would plausibly list, one pick per player. Picks above
            80% are withheld: backtesting shows the model is unreliable there.
          </p>
        </div>
      </Card>

      {isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-48 rounded-card" />)}
        </div>
      ) : isError ? (
        <Card>
          <EmptyState icon={AlertCircle} tone="negative" title="Couldn't load top picks" description={error?.message}
                      action={<Button variant="secondary" size="sm" onClick={() => refetch()}>Retry</Button>} />
        </Card>
      ) : !picks.length ? (
        <Card>
          <EmptyState icon={TrendingUp} title="Nothing to suggest yet"
                      description="No upcoming games in range, or the model agrees with recent form on every starter." />
        </Card>
      ) : (
        <ol className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
          {picks.map((pick) => (
            <li key={`${pick.game_id}-${pick.player_id}-${pick.prop}`} className="flex">
              <PickCard pick={pick} className="w-full" />
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
