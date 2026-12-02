// src/pages/PlaybookPage.jsx - /playbook (items 24, 24g).
//
// "Build me a slip." The main screen: sport chips, how many picks, a minimum
// chance (60 / 70 / 80%), and buttons that open windows for Games, Stats,
// More filters and Players & teams (no giant lists, item 26e). Settings are
// remembered on this device.
//
// Each build sends the picks from the last few slips shown, and the backend
// keeps at most half of them, so "New slip" really gives a new slip
// (playbook/generator.py). Results read like item 25: a summary line, the
// average chance, how many we expect to hit, and a stat strip per pick. The
// all-picks-hit chance is only under Details.
import React, { useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronDown, Lock, LockOpen, Minus, Plus, RefreshCw, Shuffle, X } from "lucide-react";

import Button from "../components/ui/Button.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import AuthModal from "../components/AuthModal.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import { SportChips } from "../components/filters/FilterBar.jsx";
import StatStrip from "../components/picks/StatStrip.jsx";
import PlayerTeamPicker from "../components/playbook/PlayerTeamPicker.jsx";
import { GamesButton, MoreButton, StatsButton } from "../components/playbook/FilterWindows.jsx";
import { MORE_DEFAULTS, useSportGroups } from "../components/playbook/filterState.js";
import { api } from "../services/api.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import { useLeagues } from "../hooks/useLeagues.js";
import { useAllTopPicks } from "../hooks/useHub.js";
import { DIRECTION_CLASSES, marketLabel } from "../design/icons.js";
import { lineText, marketWord, opponentText } from "../utils/sheet.js";
import { COPY } from "../copy/index.js";
import { HELPLINE } from "../config/legal.js";
import { cn } from "../utils/cn.js";

const T = COPY.playbook;
const CHANCES = [60, 70, 80];
const STORE = "fieldday-playbook";
const RECENT_SLIPS = 3;            // send the picks from the last 3 slips shown
const DEFAULTS = {
  sports: [], legs: 3, min_chance: 70, ...MORE_DEFAULTS,
  include_games: [], exclude_games: [], must_players: [], never_players: [], include_teams: [], exclude_teams: [],
  include_markets: [], exclude_markets: [],
};
// Remembered between visits. Games change daily, so they aren't.
const REMEMBER = ["sports", "legs", "min_chance", "window", "side", "max_per_game", "one_per_team", "posted_only", "min_games",
  "exclude_markets", "must_players", "never_players", "include_teams", "exclude_teams"];

// The minimum-chance choice: Ink boxes, the chosen one filled (DESIGN.md, "Filters").
const chip = (on) => cn("inline-flex min-h-11 min-w-14 shrink-0 items-center justify-center rounded border border-content px-3 font-mono text-sm font-semibold",
                        on ? "bg-content text-canvas" : "text-content hover:bg-elevated");
const toggle = (list, v) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

function loadSettings() {
  try {
    const saved = JSON.parse(window.localStorage.getItem(STORE) || "{}");
    const out = { ...DEFAULTS };
    for (const k of REMEMBER) if (k in saved && typeof saved[k] === typeof DEFAULTS[k]) out[k] = saved[k];
    if (!CHANCES.includes(out.min_chance)) out.min_chance = DEFAULTS.min_chance;
    return out;
  } catch {
    return { ...DEFAULTS };
  }
}

function saveSettings(f) {
  try {
    window.localStorage.setItem(STORE, JSON.stringify(Object.fromEntries(REMEMBER.map((k) => [k, f[k]]))));
  } catch {
    /* private mode etc. - settings just won't stick */
  }
}

function fromUrl(f, params) {
  const out = { ...f };
  if (params.has("sports")) out.sports = params.get("sports").split(",").filter(Boolean);
  const legs = Number(params.get("picks"));
  if (legs >= 2 && legs <= 8) out.legs = legs;
  const chance = Number(params.get("chance"));
  if (CHANCES.includes(chance)) out.min_chance = chance;
  return out;
}

function toUrl(cur, f) {
  const next = new URLSearchParams(cur);
  const put = (k, v, def) => (v === def ? next.delete(k) : next.set(k, v));
  put("sports", f.sports.join(","), "");
  put("picks", String(f.legs), String(DEFAULTS.legs));
  put("chance", String(f.min_chance), String(DEFAULTS.min_chance));
  return next;
}

/** One pick on the slip, as a sheet row: the pick written out in its pen, then lock, swap, remove. */
function Leg({ leg, rank, locked, tips, onLock, onSwap, onRemove }) {
  const icon = "inline-flex h-11 w-11 items-center justify-center rounded hover:bg-elevated";
  return (
    <li className="flex items-start gap-2 py-3">
      <span className="w-6 shrink-0 pt-0.5 font-mono text-[0.8125rem] font-semibold text-accent-text">{rank}</span>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="flex min-w-0 items-center gap-1.5">
          <span className="type-row truncate">{leg.player_name}</span>
          <TeamBadge brand={leg.team_color ? { abbr: leg.team_abbr, color: leg.team_color } : null} abbr={leg.team_abbr} size="xs" />
        </p>
        <p className="type-table">
          <span className={cn("font-semibold", DIRECTION_CLASSES[leg.direction]?.text)}>{lineText(leg.direction, leg.line)}</span>{" "}
          <span className="text-content">{marketWord(marketLabel(leg.prop))}</span>
          {leg.matchup ? `, ${opponentText(leg.matchup, leg.team_abbr, leg.is_home)}` : ""}
          {!leg.line_book ? <span className="type-agate ml-2">{T.ourLine}</span> : null}
        </p>
        <StatStrip pick={leg} tips={tips} />
      </div>
      <div className="flex shrink-0 -mr-2 -mt-1.5">
        <button type="button" onClick={onLock} aria-pressed={locked} title={locked ? T.unlock : T.lock}
                aria-label={locked ? T.unlock : T.lock} className={cn(icon, locked ? "text-content" : "text-subtle")}>
          {locked ? <Lock className="h-4 w-4" strokeWidth={2.25} /> : <LockOpen className="h-4 w-4" strokeWidth={1.75} />}
        </button>
        <button type="button" onClick={onSwap} title={T.swap} aria-label={T.swap} className={cn(icon, "text-subtle hover:text-content")}>
          <Shuffle className="h-4 w-4" strokeWidth={1.75} />
        </button>
        <button type="button" onClick={onRemove} title={T.remove} aria-label={T.remove}
                className={cn(icon, "text-subtle hover:text-negative")}>
          <X className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>
    </li>
  );
}

function ResultHead({ result }) {
  const [details, setDetails] = useState(false);
  const n = result.legs.length;
  return (
    <div className="space-y-1.5 border-b-[1.5px] border-line-strong pb-3">
      <div className="flex items-start justify-between gap-4">
        <h2 className="type-section">{result.summary}</h2>
        {/* The slip's number, big (DESIGN.md, "Slip"): the average chance per pick. */}
        <p className="shrink-0 text-right">
          <span className="type-stat block">{result.avg_chance}%</span>
          <span className="type-agate">{T.perPick}</span>
        </p>
      </div>
      <p className="flex flex-wrap gap-x-4 text-[0.9375rem] text-content">
        <span>{T.avgChance(result.avg_chance)}</span>
        <span>{T.expected(result.expected_hits, n)}</span>
      </p>
      <button type="button" onClick={() => setDetails((v) => !v)} aria-expanded={details}
              className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-accent-text hover:underline">
        {T.details} <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", details && "rotate-180")} aria-hidden="true" />
      </button>
      {details ? (
        <div className="space-y-0.5 text-sm text-muted">
          <p>{T.allHit(result.all_hit, n)}</p>
          {result.same_game ? <p>{T.sameGame}</p> : null}
          <p className="type-agate">{T.slipCode(result.seed)}</p>
        </div>
      ) : null}
      {result.too_few ? (
        <p className="flex items-baseline gap-1.5 text-sm font-medium text-warning">
          <span aria-hidden="true" className="font-mono font-bold">!</span>
          {T.tooFew(result.too_few.have, result.wanted, result.too_few.loosen.join(", or ") || "loosen a filter")}
        </p>
      ) : null}
      {result.notes?.map((note) => <p key={note} className="text-sm text-muted">{note}</p>)}
      {result.skipped_new ? <p className="text-sm text-muted">{T.skippedNew(result.skipped_new, result.min_games)}</p> : null}
    </div>
  );
}

export default function PlaybookPage() {
  const { token, isAuthenticated } = useAuth();
  const slip = useBetSlip();
  const { leagues } = useLeagues();
  const pool = useAllTopPicks();
  const picks = useMemo(() => pool.data?.picks ?? [], [pool.data]);
  // Every sport with player picks gets a chip; one with nothing in the pool
  // right now (between slates, no lines yet) is shown disabled, not hidden.
  const sports = leagues.filter((l) => (l.markets ?? ["player"]).includes("player"));
  const hasPicks = (id) => !pool.data || (pool.data.leagues ?? []).includes(id);
  // Sports, picks and chance are also in the URL (26d), so a link shares them;
  // the URL wins over remembered settings when present.
  const [params, setParams] = useSearchParams();
  const [f, setF] = useState(() => fromUrl(loadSettings(), params));
  const set = (patch) => setF((cur) => ({ ...cur, ...patch }));
  useEffect(() => {
    saveSettings(f);
    setParams((cur) => toUrl(cur, f), { replace: true });
  }, [f, setParams]);
  const groups = useSportGroups(picks, f.sports, leagues);

  const [authOpen, setAuthOpen] = useState(false);
  const [locked, setLocked] = useState([]);
  const [recent, setRecent] = useState([]);          // key lists of the last few slips shown
  const [saved, setSaved] = useState(false);
  const gen = useMutation({
    mutationFn: (body) => api.post("/slips/generate", body, token),
    onSuccess: (r) => setRecent((cur) => [...cur, r.legs.map((l) => l.key)].slice(-RECENT_SLIPS)),
  });
  const result = gen.data;
  const recentKeys = useMemo(() => recent.flat(), [recent]);

  const build = (patch = {}, keep = []) => {
    setSaved(false);
    gen.mutate({ ...f, ...patch, locked: keep, exclude_keys: patch.exclude_keys ?? [], recent_keys: recentKeys });
  };
  // A new slip keeps only the picks the user locked.
  const regenerate = () => build({}, locked.filter((k) => result?.legs.some((l) => l.key === k)));
  // Swap or remove one pick: every other pick stays as it is.
  const changeLeg = (k, fewer) => {
    const others = result.legs.map((l) => l.key).filter((x) => x !== k);
    if (fewer) set({ legs: Math.max(2, f.legs - 1) });
    build({ ...(fewer ? { legs: Math.max(2, f.legs - 1) } : {}), exclude_keys: [k] }, others);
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

  const header = <PageHeader title={T.title} subtitle={T.subtitle} />;
  if (!isAuthenticated) {
    return (
      <div>
        {header}
        <div className="space-y-3 border-t-[1.5px] border-line-strong py-4">
          <div>
            <p className="type-row">{T.signIn}</p>
            <p className="type-body mt-1 text-sm">{T.signInHint}</p>
          </div>
          <Button onClick={() => setAuthOpen(true)}>{COPY.auth.signIn}</Button>
          <AuthModal open={authOpen} onClose={() => setAuthOpen(false)} />
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-3xl space-y-8">
      {header}
      <section aria-label={T.generate} className="space-y-4">
        <SportChips leagues={sports} value={f.sports} onChange={(v) => set({ sports: v })} multi empty={(id) => !hasPicks(id)} />

        <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
          <div className="space-y-1.5">
            <p className="type-agate">{T.picks}</p>
            <div className="inline-flex items-center overflow-hidden rounded border border-content">
              <button type="button" aria-label="Fewer picks" onClick={() => set({ legs: Math.max(2, f.legs - 1) })} className="inline-flex h-11 w-11 items-center justify-center text-content hover:bg-elevated"><Minus className="h-4 w-4" strokeWidth={1.75} /></button>
              <span className="inline-flex h-11 w-10 items-center justify-center border-x border-content font-mono text-base font-semibold tnum text-content" aria-live="polite">{f.legs}</span>
              <button type="button" aria-label="More picks" onClick={() => set({ legs: Math.min(8, f.legs + 1) })} className="inline-flex h-11 w-11 items-center justify-center text-content hover:bg-elevated"><Plus className="h-4 w-4" strokeWidth={1.75} /></button>
            </div>
          </div>
          <div className="space-y-1.5">
            <p id="chance-label" className="type-agate">{T.chanceLabel}</p>
            <div role="radiogroup" aria-labelledby="chance-label" className="flex gap-1.5">
              {CHANCES.map((c) => (
                <button key={c} type="button" role="radio" aria-checked={f.min_chance === c} onClick={() => set({ min_chance: c })}
                        className={chip(f.min_chance === c)}>{c}%</button>
              ))}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
          <GamesButton f={f} set={set} groups={groups} />
          <StatsButton f={f} set={set} groups={groups} />
          <MoreButton f={f} set={set} />
        </div>
        <PlayerTeamPicker f={f} set={set} pool={picks} leagues={leagues} />

        <Button onClick={() => { setLocked([]); build(); }} loading={gen.isPending} className="w-full sm:w-auto">
          {T.generate}
        </Button>
      </section>

      {gen.isError ? (
        <div className="space-y-1 border-t-[1.5px] border-line-strong py-4">
          <p className="type-row text-negative">{T.failed}</p>
          {gen.error?.message ? <p className="type-body text-sm">{gen.error.message}</p> : null}
          {/Field Pass/.test(gen.error?.message ?? "")
            ? <Link to="/settings" className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">See Field Pass</Link> : null}
        </div>
      ) : result ? (
        result.legs.length ? (
          // The slip: a Paper sheet (DESIGN.md, "Slip").
          <section aria-label={T.title} className="rounded border-[1.5px] border-line-strong bg-surface p-4 sm:p-5">
            <ResultHead result={result} />
            <ol className="divide-y divide-line border-b border-line">
              {result.legs.map((l, i) => (
                <Leg key={l.key} leg={l} rank={i + 1} tips={i === 0} locked={locked.includes(l.key)} onLock={() => setLocked((cur) => toggle(cur, l.key))}
                     onSwap={() => changeLeg(l.key, false)} onRemove={() => changeLeg(l.key, true)} />
              ))}
            </ol>
            <div className="flex flex-wrap items-center gap-3 pt-4">
              <Button onClick={save} disabled={saved}>{saved ? T.added : T.addAll}</Button>
              <Button variant="secondary" onClick={regenerate} loading={gen.isPending}>
                <RefreshCw className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" /> {locked.length ? T.regenerateRest : T.regenerate}
              </Button>
              {result.remaining_today != null ? <span className="type-agate ml-auto">{T.left(result.remaining_today)}</span> : null}
            </div>
          </section>
        ) : (
          <div className="border-t-[1.5px] border-line-strong py-4">
            <p className="type-row">{T.noneFit}</p>
            <p className="type-body mt-1 text-sm">{result.too_few?.loosen?.length ? `Try to ${result.too_few.loosen.join(", or ")}.` : T.noneFitHint}</p>
          </div>
        )
      ) : (
        <p className="type-body border-t-[1.5px] border-line-strong pt-4">{T.intro}</p>
      )}
      <p className="type-agate">
        {T.footer} Gambling problem? Call or text {HELPLINE.name}.
      </p>
    </div>
  );
}
