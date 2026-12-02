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

import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertCircle, CalendarDays, Hourglass, Info, TrendingUp } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PickCard from "../components/data/PickCard.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { useSchedule, useTopPicks } from "../hooks/useSchedule.js";
import { formatDay, gameStatus, roundWord, slateRound } from "../utils/games.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { useAllTopPicks } from "../hooks/useHub.js";
import { marketLabel } from "../design/icons.js";
import SlateBoard from "../components/data/SlateBoard.jsx";
import Modal from "../components/ui/Modal.jsx";
import SeeAll from "../components/filters/SeeAll.jsx";
import { COPY } from "../copy/index.js";
import { FilterField, FilterSheet, Segmented, StatChips } from "../components/filters/FilterBar.jsx";
import { chipClass } from "../components/filters/chip.js";
import { cn } from "../utils/cn.js";

// Player leagues get both views: the model's player picks, and the slate
// board every league has. ?view=board deep-links the second (Home uses it).
// The game filter is a button that opens a window of game cards (26e: no
// long chip rows). ?game=<id> in the URL so a game page can link straight here.
function GameFilter({ games, value, onChange }) {
  const [open, setOpen] = useState(false);
  if (!games.length) return null;
  const current = games.find((g) => g.game_id === value);
  const label = (g) => `${g.away_team_abbr ?? g.away_team_name} @ ${g.home_team_abbr ?? g.home_team_name}`;
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        <CalendarDays className="h-3.5 w-3.5" aria-hidden="true" /> {current ? `Game: ${label(current)}` : `Games: All ${games.length}`}
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Games" bodyClassName="p-0">
        <div className="grid max-h-[60vh] gap-2 overflow-y-auto p-4 sm:grid-cols-2">
          <button type="button" aria-pressed={value == null} onClick={() => { onChange(null); setOpen(false); }}
                  className={cn("rounded-lg border px-3 py-2 text-left text-sm font-semibold", value == null ? "border-accent bg-accent/10 text-accent-text" : "border-line text-content hover:border-line-strong")}>
            All games
          </button>
          {games.map((g) => (
            <button key={g.game_id} type="button" aria-pressed={value === g.game_id} onClick={() => { onChange(g.game_id); setOpen(false); }}
                    className={cn("rounded-lg border px-3 py-2 text-left", value === g.game_id ? "border-accent bg-accent/10" : "border-line hover:border-line-strong")}>
              <span className="block text-sm font-semibold text-content">{label(g)}</span>
              <span className="block text-xs text-subtle">{formatDay(g.game_date, true)}</span>
            </button>
          ))}
        </div>
      </Modal>
    </>
  );
}

// Soonest first by default: later games' lines often aren't posted yet, so the
// strongest picks on tonight's slate belong at the top.
const SORTS = [["kickoff", "Soonest game"], ["probability", "Highest %"], ["gap", "Biggest edge"]];
const DEFAULT_SORT = "kickoff";
const PAGE = 12;

const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** "Today", "Tomorrow", else "Sat Oct 11". */
function dayLabel(iso) {
  const today = new Date();
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  if (iso === isoLocal(today)) return "Today";
  if (iso === isoLocal(tomorrow)) return "Tomorrow";
  return formatDay(iso, true);
}

/**
 * The shared filter bar (26d): stat chips (common first, "More" for the
 * rest), Over/Under, and a "More filters" window for day, position, posted
 * lines and sort.
 */
function PickFilters({ picks, f, setF, allSports, gameFilter }) {
  const uniq = (key) => [...new Set(picks.map((p) => p[key]).filter(Boolean))].sort();
  const statKey = (p) => (allSports ? `${p.league}:${p.prop}` : p.prop);
  const counts = picks.reduce((m, p) => m.set(statKey(p), (m.get(statKey(p)) ?? 0) + 1), new Map());
  const stats = [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k);
  const statLabel = (k) => (k.includes(":") ? `${marketLabel(k.split(":")[1])} (${k.split(":")[0].toUpperCase()})` : marketLabel(k));
  const days = uniq("game_date");
  const extra = [f.position, f.day, f.posted, f.sort !== DEFAULT_SORT ? f.sort : ""].filter(Boolean).length;
  const sel = "rounded-md border border-line bg-canvas px-2 py-1.5 text-sm text-content";
  return (
    <div className="mb-4 space-y-2">
      <StatChips stats={stats} value={f.prop} onChange={(v) => setF({ prop: v })} label={statLabel} />
      <div className="flex flex-wrap items-center gap-2">
        <Segmented label="Over or under" value={f.side || "both"} onChange={(v) => setF({ side: v === "both" ? "" : v })}
                   options={[["both", "Both"], ["OVER", "Overs"], ["UNDER", "Unders"]]} />
        {gameFilter}
        <FilterSheet count={extra} onReset={() => setF({ position: "", day: "", posted: "", sort: DEFAULT_SORT })}>
          {days.length > 1 ? (
            <FilterField label="Game day">
              <div className="flex flex-wrap gap-1.5">
                <button type="button" aria-pressed={!f.day} onClick={() => setF({ day: "" })} className={chipClass(!f.day)}>All days</button>
                {days.map((d) => (
                  <button key={d} type="button" aria-pressed={f.day === d} onClick={() => setF({ day: d })} className={chipClass(f.day === d)}>{dayLabel(d)}</button>
                ))}
              </div>
            </FilterField>
          ) : null}
          <FilterField label="Position">
            <select aria-label="Position" value={f.position} onChange={(e) => setF({ position: e.target.value })} className={sel}>
              <option value="">All positions</option>
              {uniq("position").map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          </FilterField>
          <FilterField label="Sort">
            <select aria-label="Sort" value={f.sort} onChange={(e) => setF({ sort: e.target.value })} className={sel}>
              {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </FilterField>
          <label className="flex items-center gap-2 text-sm text-content">
            <input type="checkbox" checked={f.posted === "1"} onChange={(e) => setF({ posted: e.target.checked ? "1" : "" })} className="h-4 w-4 accent-accent" />
            Only lines an app has posted
          </label>
        </FilterSheet>
      </div>
    </div>
  );
}

/**
 * Item 27d: strong picks held back because the player's status isn't settled.
 * Shown under the list, never in it - they come back once the news is in.
 */
function WaitingOnNews({ picks }) {
  if (!picks.length) return null;
  return (
    <section className="mt-6 space-y-2">
      <h2 className="flex items-center gap-1.5 type-title">
        <Hourglass className="h-4 w-4 text-warning" aria-hidden="true" /> {COPY.availability.sectionTitle}
        <span className="text-xs font-normal text-subtle">({picks.length})</span>
      </h2>
      <p className="text-xs text-muted">{COPY.availability.sectionHint}</p>
      <SeeAll items={picks} limit={3} title={COPY.availability.sectionTitle}
              keyOf={(p) => `${p.league}-${p.game_id}-${p.player_id}-${p.prop}`}
              listClassName="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3" sheetListClassName="grid gap-3 sm:grid-cols-2"
              render={(p) => <PickCard pick={p} className="h-full w-full" />} />
    </section>
  );
}

function applyFilters(picks, f) {
  const statOk = (p) => !f.prop || (f.prop.includes(":") ? `${p.league}:${p.prop}` === f.prop : p.prop === f.prop);
  const out = picks.filter((p) => (!f.side || p.direction === f.side)
    && (!f.position || p.position === f.position) && statOk(p)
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
  // 26e: a dozen cards at a time, not 150.
  const [shown, setShown] = useState(PAGE);
  const filterKey = params.toString();
  useEffect(() => { setShown(PAGE); }, [filterKey]);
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
        overline={scope === "all" ? "All Sports"
          : `${meta.short_name}${slateRound(picks) != null ? ` · ${roundWord(league, meta.sport)} ${slateRound(picks)}` : ""}`}
        title="Top picks"
        subtitle="The strongest plays on the slate."
        actions={isFetching && !isLoading ? <span className="type-meta">Updating…</span> : null}
      />

      {scope === "sport" ? <ViewTabs view={view} onChange={setView} /> : null}
      <PickFilters picks={source} f={f} setF={setF} allSports={scope === "all"}
                   gameFilter={scope === "sport" ? <GameFilter games={filterGames} value={gameId} onChange={setGame} /> : null} />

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
        <>
          <ol className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
            {picks.slice(0, shown).map((pick) => (
              <li key={`${pick.game_id}-${pick.player_id}-${pick.prop}`} className="flex">
                <PickCard pick={pick} className="w-full" />
              </li>
            ))}
          </ol>
          {picks.length > shown ? (
            <div className="mt-4 flex justify-center">
              <Button variant="secondary" size="sm" onClick={() => setShown((n) => n + PAGE)}>
                Show more ({picks.length - shown} left)
              </Button>
            </div>
          ) : null}
        </>
      )}
      <WaitingOnNews picks={(all.data?.waiting ?? []).filter((p) => (scope === "all" || p.league === league)
                                                             && (gameId == null || p.game_id === gameId))} />
    </>
  );
}
