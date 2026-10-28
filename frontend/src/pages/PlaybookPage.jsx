// src/pages/PlaybookPage.jsx - /playbook (item 24).
//
// The question: "Build me a slip." Default screen: sports, number of legs,
// style, Generate. Everything else is under "Advanced filters". The result
// shows the combined chance (an estimate, and says so), why these legs, and
// per-leg lock / swap / remove. Same numbers as Top Picks - the backend's
// pool IS the Top Picks list (playbook/generator.py).

import React, { useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ChevronDown, Lock, LockOpen, Minus, Plus, RefreshCw, Shuffle, WandSparkles, X } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import SportIcon from "../components/brand/SportIcon.jsx";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import { useLeagues } from "../hooks/useLeagues.js";
import { useAllTopPicks } from "../hooks/useHub.js";
import { marketLabel } from "../design/icons.js";
import { HELPLINE } from "../config/legal.js";
import { cn } from "../utils/cn.js";

const STYLES = [["safer", "Safer"], ["balanced", "Balanced"], ["bigger", "Bigger swing"]];
const DEFAULTS = {
  sports: [], legs: 3, style: "balanced", window: "week", side: "", min_chance: null, max_per_game: 1, min_games: 5,
  one_per_team: false, posted_only: false, include_games: [], exclude_games: [], must_players: [],
  never_players: [], include_markets: [], exclude_markets: [],
};
const PRESETS = [
  ["Safest 3", { legs: 3, style: "safer" }],
  ["Bigger swing 5", { legs: 5, style: "bigger" }],
  ["Today's NBA only", { sports: ["nba"], window: "today" }],
];
const chip = (on) => cn("inline-flex shrink-0 items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold",
  on ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content");
const sel = "rounded-md border border-line bg-canvas px-2 py-1 text-xs text-content";
const toggle = (list, v) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
const activeCount = (f) => ["window", "side", "min_chance", "max_per_game", "min_games", "one_per_team", "posted_only",
  "include_games", "exclude_games", "include_markets", "exclude_markets"]
  .filter((k) => JSON.stringify(f[k]) !== JSON.stringify(DEFAULTS[k])).length;

const shortDay = (d) => (d ? new Date(`${d}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", month: "numeric", day: "numeric" }) : "");

// Markets and games are grouped per sport: NHL assists and NBA assists are
// different markets, and DAL @ CHI can be on the same night in three sports.
// Market keys are "league:PROP" (playbook/generator.py _market_ok).
function bySport(pool, sports, leagues) {
  const order = leagues.map((l) => l.id);
  const groups = new Map();
  for (const p of pool) {
    if (sports.length && !sports.includes(p.league)) continue;
    if (!groups.has(p.league)) groups.set(p.league, { markets: new Set(), games: new Map() });
    const g = groups.get(p.league);
    g.markets.add(p.prop);
    g.games.set(`${p.league}:${p.game_id}`, { label: p.matchup, day: p.game_date });
  }
  return [...groups.entries()]
    .sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]))
    .map(([id, g]) => ({
      id,
      name: leagues.find((l) => l.id === id)?.short_name ?? id.toUpperCase(),
      markets: [...g.markets].sort((a, b) => marketLabel(a).localeCompare(marketLabel(b))),
      games: [...g.games.entries()].sort((a, b) => String(a[1].day).localeCompare(String(b[1].day)) || a[1].label.localeCompare(b[1].label)),
    }));
}

function SportGroup({ id, name, children }) {
  return (
    <div className="space-y-1">
      <p className="flex items-center gap-1 text-2xs font-semibold uppercase tracking-wide text-subtle">
        <SportIcon league={id} size={11} title="" /> {name}
      </p>
      <div className="flex flex-wrap gap-1">{children}</div>
    </div>
  );
}

// Defined at module level: declared inside a component it would remount on
// every render, and an <input> inside it loses focus after each keystroke.
function Row({ label, hint, children }) {
  return (
    <div className="space-y-1.5">
      <p className="text-xs font-semibold text-content">{label} {hint ? <span className="font-normal text-subtle">· {hint}</span> : null}</p>
      {children}
    </div>
  );
}

// Include / exclude specific players. Only players with a pick in the
// current pool can be found - anyone else couldn't be a leg anyway.
function PlayerFilter({ f, set, pool, leagues }) {
  const leagueName = (id) => leagues.find((l) => l.id === id)?.short_name ?? id.toUpperCase();
  const players = useMemo(() => {
    const m = new Map();
    for (const p of pool) {
      if (f.sports.length && !f.sports.includes(p.league)) continue;
      m.set(`${p.league}:${p.player_id}`, { name: p.player_name, team: p.team_abbr, league: p.league });
    }
    return [...m.entries()].sort((a, b) => a[1].name.localeCompare(b[1].name));
  }, [pool, f.sports]);
  const known = useMemo(() => {
    const m = {};
    for (const p of pool) m[`${p.league}:${p.player_id}`] = p.player_name;
    return m;
  }, [pool]);
  const [q, setQ] = useState("");
  const term = q.trim().toLowerCase();
  const found = term ? players.filter(([, p]) => p.name.toLowerCase().includes(term)).slice(0, 8) : [];
  const include = (k) => { set({ must_players: toggle(f.must_players, k), never_players: f.never_players.filter((x) => x !== k) }); setQ(""); };
  const exclude = (k) => { set({ never_players: toggle(f.never_players, k), must_players: f.must_players.filter((x) => x !== k) }); setQ(""); };
  return (
    <div className="space-y-2 border-t border-line pt-3">
      <p className="text-xs font-semibold text-content">Players <span className="font-normal text-subtle">· include someone, or keep someone out</span></p>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a player" aria-label="Search a player"
             className="w-full rounded-md border border-line bg-canvas px-2 py-1.5 text-sm text-content sm:max-w-xs" />
      {term ? (
        found.length ? (
          <ul className="divide-y divide-line rounded-md border border-line sm:max-w-md">
            {found.map(([k, p]) => (
              <li key={k} className="flex items-center justify-between gap-2 px-2 py-1.5 text-sm">
                <span className="flex min-w-0 items-center gap-1.5 text-content">
                  <SportIcon league={p.league} size={12} title="" className="shrink-0 text-subtle" />
                  <span className="truncate">{p.name}</span>
                  <span className="shrink-0 text-xs text-subtle">{p.team} · {leagueName(p.league)}</span>
                </span>
                <span className="flex shrink-0 gap-1">
                  <button type="button" aria-pressed={f.must_players.includes(k)} className={chip(f.must_players.includes(k))} onClick={() => include(k)}>Include</button>
                  <button type="button" aria-pressed={f.never_players.includes(k)} className={chip(f.never_players.includes(k))} onClick={() => exclude(k)}>Exclude</button>
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="text-xs text-subtle">No one matching "{q.trim()}" has a pick right now. Players show up here once they do.</p>
      ) : null}
      {f.must_players.length || f.never_players.length ? (
        <div className="flex flex-wrap gap-1">
          {f.must_players.map((k) => (
            <button key={k} type="button" className={chip(true)} onClick={() => set({ must_players: toggle(f.must_players, k) })}
                    aria-label={`Stop including ${known[k] ?? k}`}>Include: {known[k] ?? k.split(":")[1]} <X className="h-3 w-3" /></button>))}
          {f.never_players.map((k) => (
            <button key={k} type="button" className={cn(chip(false), "line-through decoration-1")} onClick={() => set({ never_players: toggle(f.never_players, k) })}
                    aria-label={`Stop excluding ${known[k] ?? k}`}>{known[k] ?? k.split(":")[1]} <X className="h-3 w-3" /></button>))}
        </div>
      ) : null}
    </div>
  );
}

function Advanced({ f, set, pool, leagues }) {
  const groups = useMemo(() => bySport(pool, f.sports, leagues), [pool, f.sports, leagues]);
  return (
    <div className="grid gap-4 border-t border-line pt-4 sm:grid-cols-2">
      <Row label="When" hint="games in this window">
        <select aria-label="When" value={f.window} onChange={(e) => set({ window: e.target.value })} className={sel}>
          <option value="today">Today</option><option value="tomorrow">Today and tomorrow</option><option value="week">This week</option>
        </select>
      </Row>
      <Row label="Side" hint="over, under or both">
        <div className="flex gap-1">{[["", "Both"], ["OVER", "Overs"], ["UNDER", "Unders"]].map(([v, l]) => (
          <button key={v || "b"} type="button" aria-pressed={f.side === v} onClick={() => set({ side: v })} className={chip(f.side === v)}>{l}</button>))}
        </div>
      </Row>
      <Row label="Minimum chance per leg" hint="blank = the style's own">
        <select aria-label="Minimum chance" value={f.min_chance ?? ""} className={sel}
                onChange={(e) => set({ min_chance: e.target.value ? Number(e.target.value) : null })}>
          <option value="">Style default</option>{[52, 55, 58, 60, 62, 65, 70].map((v) => <option key={v} value={v}>{v}%</option>)}
        </select>
      </Row>
      <Row label="Legs per game" hint="1 keeps the combined chance honest">
        <select aria-label="Legs per game" value={f.max_per_game} onChange={(e) => set({ max_per_game: Number(e.target.value) })} className={sel}>
          {[1, 2, 3].map((v) => <option key={v} value={v}>{v === 1 ? "One per game" : `Up to ${v}`}</option>)}
        </select>
      </Row>
      <Row label="Players with at least" hint="games in our data - all picks already need 5">
        <select aria-label="Minimum games played" value={f.min_games} onChange={(e) => set({ min_games: Number(e.target.value) })} className={sel}>
          {[[5, "5 games"], [10, "10 games"], [20, "20 games"], [41, "Half a season (41)"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </Row>
      <Row label="Other">
        <label className="flex items-center gap-2 text-xs text-muted"><input type="checkbox" checked={f.one_per_team}
          onChange={(e) => set({ one_per_team: e.target.checked })} className="accent-accent" /> One pick per team</label>
        <label className="flex items-center gap-2 text-xs text-muted"><input type="checkbox" checked={f.posted_only}
          onChange={(e) => set({ posted_only: e.target.checked })} className="accent-accent" /> Only lines a DFS app or book has posted</label>
      </Row>
      <Row label="Markets" hint="per sport - picking some narrows only that sport">
        <div className="space-y-2">{groups.map((g) => (
          <SportGroup key={g.id} id={g.id} name={g.name}>
            {g.markets.map((m) => {
              const k = `${g.id}:${m}`;
              return (
                <button key={k} type="button" aria-pressed={f.include_markets.includes(k)} className={chip(f.include_markets.includes(k))}
                        onClick={() => set({ include_markets: toggle(f.include_markets, k) })}>{marketLabel(m)}</button>
              );
            })}
          </SportGroup>))}
        </div>
      </Row>
      <Row label="Games" hint="tap to leave a game out">
        <div className="space-y-2">{groups.map((g) => (
          <SportGroup key={g.id} id={g.id} name={g.name}>
            {g.games.map(([k, { label, day }]) => (
              <button key={k} type="button" aria-pressed={f.exclude_games.includes(k)}
                      className={cn(chip(false), f.exclude_games.includes(k) && "line-through opacity-60")}
                      onClick={() => set({ exclude_games: toggle(f.exclude_games, k) })}>
                {label} <span className="font-normal text-subtle">{shortDay(day)}</span>
              </button>))}
          </SportGroup>))}
        </div>
      </Row>
    </div>
  );
}

function Leg({ leg, onLock, onSwap, onRemove }) {
  return (
    <li className="flex items-start gap-3 border-t border-line px-4 py-3 first:border-t-0">
      <SportIcon league={leg.league} size={16} title="" className="mt-0.5 shrink-0 text-subtle" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold text-content">{leg.player_name}
          <span className="ml-1.5 text-xs font-normal text-subtle">{leg.team_abbr} · {leg.matchup}</span></p>
        <p className="tnum text-sm text-content">
          {leg.direction === "OVER" ? "Over" : "Under"} {leg.line} {marketLabel(leg.prop).toLowerCase()}
          <span className="ml-1.5 font-semibold text-accent-text">{leg.probability}%</span>
          {!leg.line_book ? <span className="ml-1.5 rounded bg-elevated px-1 text-2xs text-subtle">projected line</span> : null}
        </p>
        <p className="mt-0.5 text-xs text-muted">{leg.reason}</p>
      </div>
      <div className="flex shrink-0 gap-0.5">
        <button type="button" onClick={onLock} aria-pressed={leg.locked} title={leg.locked ? "Unlock" : "Lock - keep this leg"}
                aria-label={leg.locked ? "Unlock leg" : "Lock leg"}
                className={cn("rounded-md p-1.5 hover:bg-elevated", leg.locked ? "text-accent-text" : "text-subtle")}>
          {leg.locked ? <Lock className="h-4 w-4" /> : <LockOpen className="h-4 w-4" />}
        </button>
        <button type="button" onClick={onSwap} title="Swap for the next best" aria-label="Swap leg" className="rounded-md p-1.5 text-subtle hover:bg-elevated">
          <Shuffle className="h-4 w-4" />
        </button>
        <button type="button" onClick={onRemove} title="Remove" aria-label="Remove leg" className="rounded-md p-1.5 text-subtle hover:bg-elevated hover:text-negative">
          <X className="h-4 w-4" />
        </button>
      </div>
    </li>
  );
}

export default function PlaybookPage() {
  const { token, isAuthenticated } = useAuth();
  const slip = useBetSlip();
  const { leagues } = useLeagues();
  const pool = useAllTopPicks();
  // Every sport with player picks gets a chip; one with nothing in the pool
  // right now (between slates, no lines yet) is shown disabled, not hidden.
  const sports = leagues.filter((l) => (l.markets ?? ["player"]).includes("player"));
  const hasPicks = (id) => !pool.data || (pool.data.leagues ?? []).includes(id);
  const [f, setF] = useState(DEFAULTS);
  const set = (patch) => setF((cur) => ({ ...cur, ...patch }));
  const [adv, setAdv] = useState(false);
  const [locked, setLocked] = useState([]);
  const [dropped, setDropped] = useState([]);
  const [saved, setSaved] = useState(false);
  const gen = useMutation({ mutationFn: (body) => api.post("/slips/generate", body, token) });
  const result = gen.data;

  const run = ({ fresh = false, lock = locked, drop = dropped, seed } = {}) => {
    setSaved(false);
    gen.mutate({ ...f, locked: fresh ? [] : lock, exclude_keys: fresh ? [] : drop, ...(seed != null ? { seed } : {}) });
    if (fresh) { setLocked([]); setDropped([]); }
  };
  const lockLeg = (k) => { const next = toggle(locked, k); setLocked(next); };
  const changeLeg = (k, fewer) => {
    const drop = [...dropped, k];
    setDropped(drop);
    if (fewer) set({ legs: Math.max(2, f.legs - 1) });
    gen.mutate({ ...f, ...(fewer ? { legs: Math.max(2, f.legs - 1) } : {}), locked: locked.filter((x) => x !== k), exclude_keys: drop });
  };
  const save = () => {
    for (const l of result.legs) {
      slip.add({ league: l.league, gameId: l.game_id, gameDate: l.game_date, matchupLabel: l.matchup, kind: "player",
                 subjectId: l.player_id, subjectName: l.player_name, teamAbbr: l.team_abbr, teamColor: l.team_color ?? null,
                 headshotUrl: l.headshot_url ?? null, isHome: l.is_home, opponentTeamId: l.opponent_team_id, prop: l.prop,
                 projected: l.projected, line: String(l.line), postedLine: l.line_book ? l.line : null, direction: l.direction });
    }
    setSaved(true);
  };

  const header = <PageHeader title="Playbook" subtitle="Builds a slip from the highest-likelihood picks under your filters." />;
  if (!isAuthenticated) {
    return <div>{header}<Card><EmptyState icon={WandSparkles} title="Sign in to use Playbook" description="It builds a slip from today's strongest picks." /></Card></div>;
  }
  const nAdv = activeCount(f);

  return (
    <div className="space-y-4">
      {header}
      <Card className="space-y-4 p-4">
        <div className="-mx-1 flex gap-1.5 overflow-x-auto px-1" role="group" aria-label="Sports">
          <button type="button" aria-pressed={!f.sports.length} onClick={() => set({ sports: [] })} className={chip(!f.sports.length)}>All sports</button>
          {sports.map((l) => (
            <button key={l.id} type="button" aria-pressed={f.sports.includes(l.id)} onClick={() => set({ sports: toggle(f.sports, l.id) })}
                    disabled={!hasPicks(l.id) && !f.sports.includes(l.id)}
                    title={hasPicks(l.id) ? undefined : `No ${l.short_name} picks right now`}
                    className={`${chip(f.sports.includes(l.id))} disabled:cursor-not-allowed disabled:opacity-40`}>
              <SportIcon league={l.id} size={12} title="" /> {l.short_name}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted">Legs</span>
            <div className="inline-flex items-center rounded-lg border border-line">
              <button type="button" aria-label="Fewer legs" onClick={() => set({ legs: Math.max(2, f.legs - 1) })} className="p-2 text-subtle hover:text-content"><Minus className="h-4 w-4" /></button>
              <span className="tnum w-8 text-center font-semibold text-content" aria-live="polite">{f.legs}</span>
              <button type="button" aria-label="More legs" onClick={() => set({ legs: Math.min(8, f.legs + 1) })} className="p-2 text-subtle hover:text-content"><Plus className="h-4 w-4" /></button>
            </div>
          </div>
          <div role="radiogroup" aria-label="Style" className="flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
            {STYLES.map(([v, l]) => (
              <button key={v} type="button" role="radio" aria-checked={f.style === v} onClick={() => set({ style: v })}
                      className={cn("rounded-md px-3 py-1.5 text-sm font-medium", f.style === v ? "bg-accent text-accent-fg" : "text-muted hover:text-content")}>{l}</button>
            ))}
          </div>
          <Button onClick={() => run({ fresh: true })} loading={gen.isPending} className="ml-auto">
            <WandSparkles className="h-4 w-4" aria-hidden="true" /> Generate
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {PRESETS.map(([label, patch]) => (
            <button key={label} type="button" className={chip(false)} onClick={() => { const next = { ...DEFAULTS, ...patch }; setF(next); setLocked([]); setDropped([]); setSaved(false); gen.mutate(next); }}>
              {label}
            </button>
          ))}
          <button type="button" onClick={() => setAdv((v) => !v)} aria-expanded={adv}
                  className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-muted hover:text-content">
            Advanced filters{nAdv ? ` (${nAdv})` : ""}
            <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", adv && "rotate-180")} aria-hidden="true" />
          </button>
          {nAdv ? <button type="button" onClick={() => setF({ ...DEFAULTS, sports: f.sports, legs: f.legs, style: f.style, must_players: f.must_players, never_players: f.never_players })}
                          className="text-xs font-semibold text-accent-text hover:underline">Reset</button> : null}
        </div>
        <PlayerFilter f={f} set={set} pool={pool.data?.picks ?? []} leagues={leagues} />
        {adv ? <Advanced f={f} set={set} pool={pool.data?.picks ?? []} leagues={leagues} /> : null}
      </Card>

      {gen.isError ? (
        <Card><EmptyState icon={WandSparkles} tone="negative" title="Couldn't build a slip" description={gen.error?.message}
                            action={/Field Pass/.test(gen.error?.message ?? "")
                              ? <Link to="/settings" className="text-sm font-semibold text-accent-text hover:underline">See Field Pass</Link> : null} /></Card>
      ) : result ? (
        result.legs.length ? (
          <Card className="overflow-hidden">
            <div className="space-y-1 border-b border-line px-4 py-3">
              <p className="type-title text-content">
                About <span className="tnum text-accent-text">{result.combined}%</span> for all {result.legs.length} to hit
              </p>
              <p className="text-xs text-muted">{result.combined_note} {result.why}</p>
              {result.too_few ? (
                <p className="text-xs font-semibold text-warning">
                  Only {result.too_few.have} of {result.wanted} legs fit. To get more: {result.too_few.loosen.join("; ") || "loosen a filter"}.
                </p>
              ) : null}
              {result.notes?.map((n) => <p key={n} className="text-xs text-muted">{n}</p>)}
              {result.skipped_new ? (
                <p className="text-xs text-muted">
                  Skipped {result.skipped_new} {result.skipped_new === 1 ? "player" : "players"} with fewer than {result.min_games} games - change it under Advanced filters, or include one by name under Players.
                </p>
              ) : null}
            </div>
            <ul>
              {result.legs.map((l) => (
                <Leg key={l.key} leg={{ ...l, locked: locked.includes(l.key) }} onLock={() => lockLeg(l.key)}
                     onSwap={() => changeLeg(l.key, false)} onRemove={() => changeLeg(l.key, true)} />
              ))}
            </ul>
            <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3">
              <Button variant="secondary" size="sm" onClick={() => run({ seed: Math.floor(Math.random() * 1e9) })} loading={gen.isPending}>
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> {locked.length ? "Regenerate the rest" : "Regenerate"}
              </Button>
              <Button size="sm" onClick={save} disabled={saved}>{saved ? "Added to your slip" : "Add all to my slip"}</Button>
              {result.remaining_today != null ? (
                <span className="ml-auto text-2xs text-subtle">{result.remaining_today} free {result.remaining_today === 1 ? "build" : "builds"} left today</span>
              ) : null}
            </div>
          </Card>
        ) : (
          <Card><EmptyState icon={WandSparkles} title="No legs fit these filters"
                            description={result.too_few?.loosen?.length ? `Try to ${result.too_few.loosen.join(", or ")}.` : "Lines are updating; try again in a few minutes."} /></Card>
        )
      ) : (
        <Card className="p-4">
          <p className="type-body">Pick your sports, how many legs, and a style - then Generate. Chances are our estimates for each leg, corrected for how our strongest calls have actually done.</p>
        </Card>
      )}
      <p className="px-1 text-2xs text-subtle">
        Highest-likelihood legs under your filters - estimates, not guarantees or advice. 18+.
        Gambling problem? Call or text {HELPLINE.name}.
      </p>
    </div>
  );
}
