// src/pages/TopPicksPage.jsx  (the "Picks" tab)
//
// The model's strongest disagreements with recent form, as cards.
//
// Two things this screen is careful NOT to claim:
//   1. It isn't a guaranteed edge. The line is the posted DFS/book line when
//      we have one, else the player's recent average as a stand-in.
//   2. Probabilities above 70% are pulled back server-side to what such picks
//      have actually hit (core/top_picks.calibrated) - the model is
//      over-confident there - so the strongest picks show, at honest numbers.
// Only props a book would plausibly list make it (core/top_picks.py): starters
// and main rotation, real line sizes, one pick per player.

import React, { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertCircle, Info, TrendingUp } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PickCard from "../components/data/PickCard.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { useSchedule, useTopPicks } from "../hooks/useSchedule.js";
import { formatDay, gameStatus } from "../utils/games.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { useAllTopPicks } from "../hooks/useHub.js";
import { marketLabel } from "../design/icons.js";
import SlateBoard from "../components/data/SlateBoard.jsx";
import { cn } from "../utils/cn.js";

// Player leagues get both views: the model's player picks, and the slate
// board every league has. ?view=board deep-links the second (Home uses it).
// One chip per upcoming game; "All games" clears it. ?game=<id> in the URL so a
// game page can link straight here.
function GameFilter({ games, value, onChange }) {
  if (!games.length) return null;
  const chip = (active) => cn("shrink-0 rounded-full border px-3 py-1 text-xs font-semibold transition-colors",
    active ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:border-line-strong hover:text-content");
  return (
    <div className="-mx-1 mb-4 flex gap-1 overflow-x-auto px-1 pb-1" role="group" aria-label="Filter by game">
      <button type="button" aria-pressed={value == null} onClick={() => onChange(null)} className={chip(value == null)}>
        All games
      </button>
      {games.map((g) => (
        <button key={g.game_id} type="button" aria-pressed={value === g.game_id}
                onClick={() => onChange(g.game_id)} className={chip(value === g.game_id)}>
          {g.away_team_abbr ?? g.away_team_name} @ {g.home_team_abbr ?? g.home_team_name}
        </button>
      ))}
    </div>
  );
}

// Soonest first by default: later games' lines often aren't posted yet, so the
// strongest picks on tonight's slate belong at the top.
const SORTS = [["kickoff", "Soonest game"], ["probability", "Highest %"], ["gap", "Biggest edge"]];
const DEFAULT_SORT = "kickoff";

const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** "Today", "Tomorrow", else "Sat Oct 11". */
function dayLabel(iso) {
  const today = new Date();
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  if (iso === isoLocal(today)) return "Today";
  if (iso === isoLocal(tomorrow)) return "Tomorrow";
  return formatDay(iso, true);
}

/** One chip per game day on the list, plus "Posted lines only". */
function DayFilter({ picks, f, setF }) {
  const days = [...new Set(picks.map((p) => p.game_date).filter(Boolean))].sort();
  const chip = (active) => cn("shrink-0 rounded-full border px-3 py-1 text-xs font-semibold",
    active ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content");
  if (days.length < 2 && !picks.some((p) => p.line_book)) return null;
  return (
    <div className="-mx-1 mb-3 flex items-center gap-1 overflow-x-auto px-1" role="group" aria-label="Game day">
      {days.length > 1 ? (
        <>
          <button type="button" aria-pressed={!f.day} onClick={() => setF({ day: "" })} className={chip(!f.day)}>All days</button>
          {days.map((d) => (
            <button key={d} type="button" aria-pressed={f.day === d} onClick={() => setF({ day: d })} className={chip(f.day === d)}>
              {dayLabel(d)}
            </button>
          ))}
        </>
      ) : null}
      <button type="button" aria-pressed={f.posted === "1"} onClick={() => setF({ posted: f.posted === "1" ? "" : "1" })}
              className={cn(chip(f.posted === "1"), days.length > 1 && "ml-2")}
              title="Only picks against a line a book or DFS app has actually posted">
        Posted lines only
      </button>
    </div>
  );
}

/** Side and sort up front; position and market under "More filters" (23k). */
function PickFilters({ picks, f, setF }) {
  const uniq = (key) => [...new Set(picks.map((p) => p[key]).filter(Boolean))].sort();
  const extra = [f.position, f.prop].filter(Boolean).length;
  const [more, setMore] = useState(extra > 0);
  const sel = "rounded-md border border-line bg-canvas px-2 py-1 text-xs text-content";
  const chip = (active) => cn("rounded-full border px-3 py-1 text-xs font-semibold",
    active ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content");
  return (
    <div className="mb-4 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1" role="group" aria-label="Over or under">
          {[["", "Both"], ["OVER", "Overs"], ["UNDER", "Unders"]].map(([v, l]) => (
            <button key={v || "both"} type="button" aria-pressed={f.side === v} onClick={() => setF({ side: v })}
                    className={chip(f.side === v)}>{l}</button>
          ))}
        </div>
        <button type="button" onClick={() => setMore((v) => !v)} aria-expanded={more}
                className="text-xs font-semibold text-muted hover:text-content">
          More filters{extra ? ` (${extra})` : ""}
        </button>
        <label className="ml-auto flex items-center gap-1 text-xs text-muted">Sort
          <select aria-label="Sort" value={f.sort} onChange={(e) => setF({ sort: e.target.value })} className={sel}>
            {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
      </div>
      {more ? (
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Position" value={f.position} onChange={(e) => setF({ position: e.target.value })} className={sel}>
            <option value="">All positions</option>
            {uniq("position").map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
          <select aria-label="Market" value={f.prop} onChange={(e) => setF({ prop: e.target.value })} className={sel}>
            <option value="">All markets</option>
            {uniq("prop").map((m) => <option key={m} value={m}>{marketLabel(m)}</option>)}
          </select>
          {extra ? (
            <button type="button" onClick={() => setF({ position: "", prop: "" })}
                    className="text-xs font-semibold text-accent-text hover:underline">Reset</button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function applyFilters(picks, f) {
  const out = picks.filter((p) => (!f.side || p.direction === f.side)
    && (!f.position || p.position === f.position) && (!f.prop || p.prop === f.prop)
    && (!f.day || p.game_date === f.day) && (f.posted !== "1" || p.line_book));
  const by = {
    probability: (a, b) => (b.probability ?? 0) - (a.probability ?? 0),
    gap: (a, b) => Math.abs(b.gap_sds ?? 0) - Math.abs(a.gap_sds ?? 0),
    kickoff: (a, b) => String(a.game_date ?? "").localeCompare(String(b.game_date ?? "")) || (b.probability ?? 0) - (a.probability ?? 0),
  }[f.sort];
  return by ? [...out].sort(by) : out;
}

function ViewTabs({ view, onChange }) {
  return (
    <div role="tablist" aria-label="Picks view" className="mb-4 flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
      {[["picks", "Player picks"], ["board", "Game Radar"]].map(([id, label]) => (
        <button key={id} role="tab" type="button" aria-selected={view === id} onClick={() => onChange(id)}
                className={cn("flex-1 rounded-md py-1.5 text-sm font-medium transition-colors",
                  view === id ? "bg-accent text-accent-fg" : "text-muted hover:bg-elevated hover:text-content")}>
          {label}
        </button>
      ))}
    </div>
  );
}

const URL_KEYS = { side: "side", position: "pos", prop: "market", sort: "sort", day: "day", posted: "posted" };

/**
 * Everything this page shows is in the URL: ?sport= (the sport tabs above -
 * "all" by default), side, pos, market, sort, game, view. So Back from a
 * player returns to exactly this list, and the highlighted tab can never
 * disagree with the cards.
 */
export default function TopPicksPage() {
  const [params, setParams] = useSearchParams();
  const sportParam = params.get("sport") || "all";
  const scope = sportParam === "all" ? "all" : "sport";
  const league = scope === "all" ? null : sportParam;
  const f = { side: params.get("side") || "", position: params.get("pos") || "", prop: params.get("market") || "",
              sort: params.get("sort") || DEFAULT_SORT, day: params.get("day") || "", posted: params.get("posted") || "" };
  const setF = (patch) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (!v || (k === "sort" && v === DEFAULT_SORT)) next.delete(URL_KEYS[k]); else next.set(URL_KEYS[k], v);
    }
    setParams(next, { replace: true });
  };
  const all = useAllTopPicks();
  const gameParam = params.get("game");
  const gameId = gameParam != null && gameParam !== "" && !Number.isNaN(Number(gameParam)) ? Number(gameParam) : null;
  const { data, isLoading, isError, error, refetch, isFetching } =
    useTopPicks(league, gameId != null ? { gameId, limit: 50, days: 21 } : {});
  const meta = useLeagueMeta(league);
  const source = scope === "all" ? all.data?.picks ?? [] : data || [];
  const picks = applyFilters(source, f);
  const schedule = useSchedule(league);
  // Games a pick can still be made on: not final, not kicked off.
  const filterGames = (schedule.data ?? []).filter((g) => {
    const st = gameStatus(g);
    return st === "upcoming";
  });
  const setGame = (id) => {
    const next = new URLSearchParams(params);
    if (id == null) next.delete("game"); else next.set("game", String(id));
    setParams(next, { replace: true });
  };
  const view = params.get("view") === "board" ? "board" : "picks";
  const setView = (v) => {
    const next = new URLSearchParams(params);
    if (v === "board") next.set("view", "board"); else next.delete("view");
    setParams(next, { replace: true });
  };

  if (!meta.hasPlayers && scope !== "all") {
    // Game-lines leagues (CFB) have no player props to rank; the slate board
    // sorts the week's games instead (components/data/SlateBoard.jsx).
    return (
      <div className="space-y-4">
        <PageHeader overline={meta.short_name} title="Game Radar"
                    subtitle="Upsets, toss-ups and totals worth a look." />
        <SlateBoard league={league} />
      </div>
    );
  }

  if (view === "board" && scope !== "all") {
    return (
      <div className="space-y-4">
        <PageHeader overline={meta.short_name} title="Game Radar"
                    subtitle="Upsets, toss-ups and totals worth a look." />
        <ViewTabs view={view} onChange={setView} />
        <SlateBoard league={league} />
      </div>
    );
  }

  return (
    <>
      <PageHeader
        overline={scope === "all" ? "All Sports" : `${meta.short_name}${picks[0]?.week != null ? ` · Week ${picks[0].week}` : ""}`}
        title="Top picks"
        subtitle="The strongest plays on the slate."
        actions={isFetching && !isLoading ? <span className="type-meta">Updating…</span> : null}
      />

      {scope === "sport" ? (
        <>
          <ViewTabs view={view} onChange={setView} />
          <GameFilter games={filterGames} value={gameId} onChange={setGame} />
        </>
      ) : null}
      <DayFilter picks={source} f={f} setF={setF} />
      <PickFilters picks={source} f={f} setF={setF} />

      <p className="mb-4 flex items-center gap-1.5 text-xs text-muted">
        <Info className="h-3.5 w-3.5 shrink-0 text-subtle" aria-hidden="true" />
        Posted lines where available, otherwise the player's recent average.
      </p>

      {(scope === "all" ? all.isLoading : isLoading) ? (
        <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-48 rounded-card" />)}
        </div>
      ) : (scope === "all" ? all.isError : isError) ? (
        <Card>
          <EmptyState icon={AlertCircle} tone="negative" title="Couldn't load top picks" description={error?.message}
                      action={<Button variant="secondary" size="sm" onClick={() => refetch()}>Retry</Button>} />
        </Card>
      ) : !picks.length ? (
        <Card>
          <EmptyState icon={TrendingUp}
                      title={source.length ? "No picks match these filters" : gameId != null ? "No picks in this game" : "Nothing to suggest yet"}
                      description={gameId != null
                        ? "Nothing stands out in this game yet."
                        : "Check back closer to game time."} />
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
