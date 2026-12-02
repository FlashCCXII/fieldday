// src/pages/TopPicksPage.jsx  (Top plays: "See all" from Today's sheet)
//
// Every pick the model features, as play rows (DESIGN.md, "Play row"), grouped
// by game day when sorted soonest first. Every row is a top play, so every row
// carries the highlighter: the yellow means the same thing on every page.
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
import { CalendarDays } from "lucide-react";

import Button from "../components/ui/Button.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import PlayRow, { PlayHeads } from "../components/sheet/PlayRow.jsx";
import { useSchedule, useTopPicks } from "../hooks/useSchedule.js";
import { formatDay, gameStatus, roundWord, slateRound } from "../utils/games.js";
import { useLeagueMeta, useLeagues } from "../hooks/useLeagues.js";
import { useAllTopPicks } from "../hooks/useHub.js";
import { marketLabel } from "../design/icons.js";
import SlateBoard from "../components/data/SlateBoard.jsx";
import Modal from "../components/ui/Modal.jsx";
import SeeAll from "../components/filters/SeeAll.jsx";
import { COPY } from "../copy/index.js";
import { FilterField, FilterSheet, Segmented, StatChips } from "../components/filters/FilterBar.jsx";
import { chipClass } from "../components/filters/chip.js";
import { cn } from "../utils/cn.js";
import { useNow } from "../hooks/useNow.js";

const T = COPY.topPlays;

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
        <CalendarDays className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" /> {current ? T.gameOne(label(current)) : T.gamesAll(games.length)}
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Games" bodyClassName="p-0">
        <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto px-4 pb-2">
          {[null, ...games].map((g) => {
            const on = g ? value === g.game_id : value == null;
            return (
              <li key={g?.game_id ?? "all"}>
                <button type="button" aria-pressed={on} onClick={() => { onChange(g ? g.game_id : null); setOpen(false); }}
                        className={cn("flex min-h-12 w-full items-center justify-between gap-3 border-l-[3px] px-3 text-left hover:bg-elevated",
                                      on ? "border-accent" : "border-transparent")}>
                  <span className={cn("text-[0.9375rem]", on ? "font-bold text-content" : "font-medium text-content")}>{g ? label(g) : T.allGames}</span>
                  {g ? <span className="type-agate">{formatDay(g.game_date, true)}</span> : null}
                </button>
              </li>
            );
          })}
        </ul>
      </Modal>
    </>
  );
}

// Soonest first by default: later games' lines often aren't posted yet, so the
// strongest picks on tonight's slate belong at the top.
const SORTS = Object.entries(T.sorts);
const DEFAULT_SORT = "kickoff";
const PAGE = 12;

const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** "Today", "Tomorrow", else "Sat Oct 11". */
function dayLabel(iso) {
  const today = new Date();
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  if (iso === isoLocal(today)) return T.today;
  if (iso === isoLocal(tomorrow)) return T.tomorrow;
  return formatDay(iso, true);
}

/**
 * The shared filter bar (26d): stat chips (common first, "More" for the
 * rest), Over/Under, and a "More filters" window for day, position, posted
 * lines and sort.
 */
function PickFilters({ picks, f, setF, allSports, gameFilter }) {
  const { leagues } = useLeagues();
  const short = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  const uniq = (key) => [...new Set(picks.map((p) => p[key]).filter(Boolean))].sort();
  const statKey = (p) => (allSports ? `${p.league}:${p.prop}` : p.prop);
  const counts = picks.reduce((m, p) => m.set(statKey(p), (m.get(statKey(p)) ?? 0) + 1), new Map());
  const stats = [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k);
  const statLabel = (k) => {
    if (!k.includes(":")) return marketLabel(k);
    const [lg, prop] = k.split(":");
    return `${marketLabel(prop)} (${short[lg] ?? lg.toUpperCase()})`;
  };
  const days = uniq("game_date");
  const extra = [f.position, f.day, f.posted, f.sort !== DEFAULT_SORT ? f.sort : ""].filter(Boolean).length;
  const sel = "min-h-11 rounded border border-content bg-canvas px-2 text-base text-content";
  return (
    <div className="mb-3 space-y-2">
      <StatChips stats={stats} value={f.prop} onChange={(v) => setF({ prop: v })} label={statLabel} />
      <div className="flex flex-wrap items-center gap-2">
        <Segmented label="Over or under" value={f.side || "both"} onChange={(v) => setF({ side: v === "both" ? "" : v })}
                   options={[["both", "Both"], ["OVER", "Overs"], ["UNDER", "Unders"]]} />
        {gameFilter}
        <FilterSheet count={extra} onReset={() => setF({ position: "", day: "", posted: "", sort: DEFAULT_SORT })}>
          {days.length > 1 ? (
            <FilterField label={T.gameDay}>
              <div className="flex flex-wrap gap-x-3">
                <button type="button" aria-pressed={!f.day} onClick={() => setF({ day: "" })} className={chipClass(!f.day)}>{T.allDays}</button>
                {days.map((d) => (
                  <button key={d} type="button" aria-pressed={f.day === d} onClick={() => setF({ day: d })} className={chipClass(f.day === d)}>{dayLabel(d)}</button>
                ))}
              </div>
            </FilterField>
          ) : null}
          <FilterField label={T.position}>
            <select aria-label={T.position} value={f.position} onChange={(e) => setF({ position: e.target.value })} className={sel}>
              <option value="">{T.allPositions}</option>
              {uniq("position").map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          </FilterField>
          <FilterField label={T.sort}>
            <select aria-label={T.sort} value={f.sort} onChange={(e) => setF({ sort: e.target.value })} className={sel}>
              {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </FilterField>
          <label className="flex min-h-11 items-center gap-2 text-[0.9375rem] text-content">
            <input type="checkbox" checked={f.posted === "1"} onChange={(e) => setF({ posted: e.target.checked ? "1" : "" })} className="h-5 w-5 accent-[rgb(var(--fd-content))]" />
            {T.postedOnly}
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
function WaitingOnNews({ picks, now }) {
  if (!picks.length) return null;
  return (
    <section aria-labelledby="waiting" className="mt-10">
      <SectionHead id="waiting" title={COPY.availability.sectionTitle} note={String(picks.length)} />
      <p className="type-body pt-2 text-sm">{COPY.availability.sectionHint}</p>
      <SeeAll items={picks} limit={3} title={COPY.availability.sectionTitle} as="ol"
              keyOf={(p) => `${p.league}-${p.game_id}-${p.player_id}-${p.prop}`}
              listClassName="divide-y divide-line border-b border-line" sheetListClassName="divide-y divide-line px-4"
              render={(p, i) => <PlayRow pick={p} rank={i + 1} now={now} />} />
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
    // Posted lines before stand-ins within a day (Daniel, Phase 2), then chance.
    kickoff: (a, b) => String(a.game_date ?? "").localeCompare(String(b.game_date ?? ""))
      || Number(Boolean(b.line_book)) - Number(Boolean(a.line_book)) || (b.probability ?? 0) - (a.probability ?? 0),
  }[f.sort];
  return by ? [...out].sort(by) : out;
}

function ViewTabs({ view, onChange }) {
  return (
    <div role="tablist" aria-label="Picks view" className="mb-4 flex gap-4 border-b border-line">
      {[["picks", T.views.picks], ["board", T.views.radar]].map(([id, label]) => (
        <button key={id} role="tab" type="button" aria-selected={view === id} onClick={() => onChange(id)}
                className={chipClass(view === id)}>
          {label}
        </button>
      ))}
    </div>
  );
}

/** The rows, under a head per game day when sorted soonest first. Rank runs on across days. */
function PlayList({ picks, byDay, now }) {
  const groups = [];
  for (const p of picks) {
    const key = byDay ? p.game_date ?? "" : "all";
    if (!groups.length || groups[groups.length - 1].key !== key) groups.push({ key, rows: [] });
    groups[groups.length - 1].rows.push(p);
  }
  let rank = 0;
  return (
    <div className="space-y-6">
      {groups.map((g) => (
        <section key={g.key} aria-label={byDay ? dayLabel(g.key) : undefined}>
          {byDay ? <SectionHead title={dayLabel(g.key)} note={String(g.rows.length)} /> : <div className="border-b-[1.5px] border-line-strong" />}
          <PlayHeads />
          <ol className="divide-y divide-line border-b border-line">
            {g.rows.map((p) => {
              rank += 1;
              return <PlayRow key={`${p.league}-${p.game_id}-${p.player_id}-${p.prop}`} pick={p} rank={rank} marked index={rank - 1} now={now} />;
            })}
          </ol>
        </section>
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
  const now = useNow();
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
        <PageHeader overline={meta.short_name} title={T.views.radar} subtitle={T.radarSubtitle} />
        <SlateBoard league={league} />
      </div>
    );
  }

  if (view === "board" && scope !== "all") {
    return (
      <div className="space-y-4">
        <PageHeader overline={meta.short_name} title={T.views.radar} subtitle={T.radarSubtitle} />
        <ViewTabs view={view} onChange={setView} />
        <SlateBoard league={league} />
      </div>
    );
  }

  const loading = scope === "all" ? all.isLoading : isLoading;
  const failed = scope === "all" ? all.isError : isError;
  return (
    <>
      <PageHeader
        overline={scope === "all" ? T.allSports
          : [meta.short_name, slateRound(picks) != null ? `${roundWord(league, meta.sport)} ${slateRound(picks)}` : null].filter(Boolean).join(", ")}
        title={T.title}
        subtitle={T.subtitle}
        actions={isFetching && !isLoading ? <span className="type-agate">{T.updating}</span> : null}
      />

      {/* A sheet's width: long enough for the figures, short enough to read across. */}
      <div className="max-w-3xl">
      {scope === "sport" ? <ViewTabs view={view} onChange={setView} /> : null}
      <PickFilters picks={source} f={f} setF={setF} allSports={scope === "all"}
                   gameFilter={scope === "sport" ? <GameFilter games={filterGames} value={gameId} onChange={setGame} /> : null} />
      <p className="type-agate mb-5">{T.source}</p>

      {loading ? (
        <ul className="divide-y divide-line" aria-hidden="true">
          {Array.from({ length: 8 }).map((_, i) => <li key={i} className="py-2.5"><div className="skeleton h-10" /></li>)}
        </ul>
      ) : failed ? (
        <div className="space-y-3 border-t-[1.5px] border-line-strong py-4">
          <p className="type-body">{COPY.sheet.loadFailed}</p>
          <Button variant="secondary" size="sm" onClick={() => (scope === "all" ? all.refetch() : refetch())}>Try again</Button>
          {error?.message ? <p className="type-agate">{error.message}</p> : null}
        </div>
      ) : !picks.length ? (
        <p className="type-body border-t-[1.5px] border-line-strong py-4">
          {source.length ? T.noMatch : gameId != null ? T.noGame : T.none}
        </p>
      ) : (
        <>
          <PlayList picks={picks.slice(0, shown)} byDay={f.sort === "kickoff"} now={now} />
          {picks.length > shown ? (
            <div className="mt-5 flex justify-center">
              <Button variant="secondary" size="sm" onClick={() => setShown((n) => n + PAGE)}>{T.showMore(picks.length - shown)}</Button>
            </div>
          ) : null}
        </>
      )}
      <WaitingOnNews now={now} picks={(all.data?.waiting ?? []).filter((p) => (scope === "all" || p.league === league)
                                                                       && (gameId == null || p.game_id === gameId))} />
      </div>
    </>
  );
}
