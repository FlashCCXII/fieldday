// src/pages/PastWeeksPage.jsx
//
// Past weeks (item 18): projections AS THEY STOOD before kickoff - read from
// the archive, never recomputed - next to what happened, with a scorecard.
//
// Reconstructed weeks (from before the archive existed) are labelled on every
// row. Small samples carry their n and a "small sample" tag instead of a
// headline number.

import React, { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, History, Check, X } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { api } from "../services/api.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { marketLabel } from "../design/icons.js";
import { cn } from "../utils/cn.js";

const fmt = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
const signed = (v) => (v == null ? "—" : `${v > 0 ? "+" : ""}${Number(v).toFixed(1)}`);

function SmallTag({ n }) {
  return <span className="ml-1 rounded bg-elevated px-1 py-0.5 text-2xs text-subtle">n={n}, small sample</span>;
}

/** Bust-boom range with the projection, the line and the actual marked. */
function MiniRange({ lower, upper, projected, line, actual }) {
  const vals = [lower, upper, projected, line, actual].filter((v) => v != null).map(Number);
  if (lower == null || upper == null || !vals.length) return null;
  const min = Math.min(...vals), max = Math.max(...vals);
  const pad = (max - min) * 0.08 || 1;
  const pct = (v) => ((Number(v) - (min - pad)) / (max - min + 2 * pad)) * 100;
  const inRange = actual != null && actual >= lower && actual <= upper;
  return (
    <div className="relative h-3 w-28 shrink-0" aria-hidden="true">
      <div className="absolute top-1 h-1 w-full rounded-full bg-elevated" />
      <div className="absolute top-1 h-1 rounded-full bg-accent/40"
           style={{ left: `${pct(lower)}%`, width: `${pct(upper) - pct(lower)}%` }} />
      <div className="absolute top-0 h-3 w-0.5 bg-content" style={{ left: `${pct(projected)}%` }} title="Projected" />
      {line != null ? <div className="absolute top-0 h-3 w-px bg-subtle" style={{ left: `${pct(line)}%` }} /> : null}
      {actual != null ? (
        <div className={cn("absolute top-0.5 h-2 w-2 -translate-x-1/2 rounded-full ring-2 ring-surface",
                           inRange ? "bg-positive" : "bg-negative")}
             style={{ left: `${pct(actual)}%` }} title={`Actual ${actual}`} />
      ) : null}
    </div>
  );
}

function StatLine({ label, s }) {
  if (!s || !s.n) return null;
  return (
    <tr className="border-t border-line">
      <td className="py-1.5 pr-3 text-content">{label}{s.small ? <SmallTag n={s.n} /> : null}</td>
      <td className="tnum py-1.5 pr-3 text-right">{s.n}</td>
      <td className="tnum py-1.5 pr-3 text-right">{fmt(s.mae, 2)}</td>
      <td className="tnum py-1.5 pr-3 text-right">{signed(s.bias)}</td>
      <td className="tnum py-1.5 text-right">{s.hit_rate == null ? "—" : `${s.hit_rate}%`}</td>
    </tr>
  );
}

function Breakdown({ title, groups, label = (k) => k }) {
  const keys = Object.keys(groups || {});
  if (!keys.length) return null;
  return (
    <div className="min-w-0">
      <p className="mb-1 text-2xs font-semibold uppercase tracking-wider text-subtle">{title}</p>
      <table className="w-full text-xs text-muted">
        <thead><tr className="text-left text-2xs text-subtle">
          <th className="pb-1 font-medium" /><th className="pb-1 pr-3 text-right font-medium">n</th>
          <th className="pb-1 pr-3 text-right font-medium">MAE</th><th className="pb-1 pr-3 text-right font-medium">Bias</th>
          <th className="pb-1 text-right font-medium">Hit</th>
        </tr></thead>
        <tbody>{keys.map((k) => <StatLine key={k} label={label(k)} s={groups[k]} />)}</tbody>
      </table>
    </div>
  );
}

function Scorecard({ card, title }) {
  const o = card.overall;
  return (
    <Card className="space-y-4 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="type-section">{title}</h2>
        <p className="text-xs text-subtle">
          {o.n} graded{card.dnp ? ` · ${card.dnp} DNP (excluded)` : ""}{card.pending ? ` · ${card.pending} awaiting results` : ""}
          {card.reconstructed ? ` · ${card.reconstructed} reconstructed` : ""}
        </p>
      </div>
      {!o.n ? (
        <p className="type-body">No results yet - this fills in as games finish.</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[["Avg miss (MAE)", fmt(o.mae, 2)], ["Bias (proj − actual)", signed(o.bias)],
              ["Picked side hit", o.hit_rate == null ? "—" : `${o.hit_rate}%`],
              ["Inside boom/bust", card.range.coverage == null ? "—" : `${card.range.coverage}%`]].map(([k, v]) => (
              <div key={k} className="rounded-lg border border-line p-2.5">
                <p className="text-2xs text-subtle">{k}</p>
                <p className="type-stat-lg tnum text-content">{v}</p>
              </div>
            ))}
          </div>
          <p className="text-xs text-muted">
            The boom/bust range is ±1 standard deviation, so about {card.range.nominal}% of results should land inside it.
            {o.small ? ` Only ${o.n} results so far - read these as noisy.` : ""}
          </p>
          <div>
            <p className="mb-1 text-2xs font-semibold uppercase tracking-wider text-subtle">
              Calibration - when we said X%, how often it hit
            </p>
            <div className="grid grid-cols-5 gap-1.5">
              {card.calibration.map((b) => (
                <div key={b.bucket} className="rounded-md border border-line p-2 text-center">
                  <p className="text-2xs text-subtle">{b.bucket}</p>
                  <p className="tnum text-sm font-semibold text-content">{b.hit_rate == null ? "—" : `${b.hit_rate}%`}</p>
                  <p className={cn("text-2xs", b.small ? "text-subtle" : "text-muted")}>n={b.n}</p>
                </div>
              ))}
            </div>
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <Breakdown title="By market" groups={card.by_market} label={marketLabel} />
            <Breakdown title="By position" groups={card.by_position} />
            <Breakdown title="By consistency" groups={card.by_consistency}
                       label={(k) => k.charAt(0).toUpperCase() + k.slice(1)} />
          </div>
        </>
      )}
    </Card>
  );
}

const DAY = new Intl.DateTimeFormat(undefined, { weekday: "short" });
const TIME = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

/** The week's games in the order they were played - pick one to see it. */
function GameStrip({ games, selected, onSelect }) {
  if (!games.length) return null;
  return (
    <div role="tablist" aria-label="Games" className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1">
      {games.map((g) => {
        const kick = g.kickoff_at ? new Date(g.kickoff_at) : null;
        const when = kick ? `${DAY.format(kick)} ${TIME.format(kick)}` : g.game_date;
        const final = g.away_score != null && g.home_score != null;
        return (
          <button key={g.game_id} type="button" role="tab" aria-selected={selected === g.game_id}
                  onClick={() => onSelect(g.game_id)}
                  className={cn("w-36 shrink-0 rounded-lg border px-3 py-2 text-left transition-colors",
                                selected === g.game_id ? "border-accent bg-accent/10" : "border-line hover:border-line-strong")}>
            <p className="text-2xs text-subtle">{when}</p>
            <p className="tnum text-sm font-semibold text-content">
              {g.away_abbr ?? g.matchup?.split(" @ ")[0]} {final ? g.away_score : ""}
              <span className="text-subtle"> @ </span>
              {g.home_abbr ?? g.matchup?.split(" @ ")[1]} {final ? g.home_score : ""}
            </p>
            <p className="text-2xs text-muted">
              {g.graded ? `${g.hits}/${g.graded} picks hit` : `${g.projections} projections`}
              {g.reconstructed ? " · recon." : ""}
            </p>
          </button>
        );
      })}
    </div>
  );
}

function ResultRow({ r }) {
  const pending = !r.settled;
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
      <div className="min-w-[10rem] flex-1">
        <p className="truncate font-medium text-content">
          {r.player_name} <span className="text-xs font-normal text-subtle">{r.position} · {r.team_abbr}</span>
        </p>
        <p className="text-xs text-muted">
          {marketLabel(r.market)}
          {r.kind === "reconstructed" ? <span className="ml-1.5 rounded bg-elevated px-1 text-2xs text-subtle">reconstructed</span> : null}
        </p>
      </div>
      <MiniRange lower={r.lower} upper={r.upper} projected={r.projected} line={r.line} actual={r.actual} />
      <div className="tnum w-14 text-right"><p className="text-2xs text-subtle">Proj</p>{fmt(r.projected)}</div>
      <div className="tnum w-14 text-right">
        <p className="text-2xs text-subtle">Actual</p>
        {r.dnp ? <span className="text-subtle">DNP</span> : pending ? <span className="text-subtle">—</span> : fmt(r.actual)}
      </div>
      <div className="tnum w-12 text-right"><p className="text-2xs text-subtle">Diff</p>{signed(r.diff)}</div>
      <div className="tnum w-28 text-right">
        <p className="text-2xs text-subtle">{r.line_source?.startsWith("posted") ? "Posted line" : "Projected line"}</p>
        {r.side ? `${r.side === "OVER" ? "O" : "U"} ${fmt(r.line)} · ${Math.round(r.p_side)}%` : "—"}
      </div>
      <div className="w-6">
        {r.hit === true ? <Check className="h-4 w-4 text-positive" aria-label="Hit" />
          : r.hit === false ? <X className="h-4 w-4 text-negative" aria-label="Miss" /> : null}
      </div>
    </li>
  );
}

// Sports with player projections (backend history/routes.py SUPPORTED).
const SUPPORTED = ["nfl", "nba", "wnba", "mlb", "nhl"];

export default function PastWeeksPage({ league }) {
  const meta = useLeagueMeta(league);
  const [params, setParams] = useSearchParams();
  const [position, setPosition] = useState(null);
  const [market, setMarket] = useState("");
  const [scope, setScope] = useState("week");

  const weeks = useQuery({
    enabled: SUPPORTED.includes(league),
    queryKey: ["history-weeks", league],
    queryFn: () => api.get(`/history/weeks?league=${league}`),
  });
  const list = weeks.data ?? [];
  const fallback = list.find((w) => w.settled > 0) ?? list[0];
  // A week from the URL only counts if this sport has it (switching sport
  // keeps the query string).
  const asked = list.find((w) => w.season === Number(params.get("season")) && w.week === Number(params.get("week")));
  const season = (asked ?? fallback)?.season;
  const week = (asked ?? fallback)?.week;
  const idx = list.findIndex((w) => w.season === season && w.week === week);
  const go = (w) => w && setParams({ season: String(w.season), week: String(w.week) }, { replace: true });

  const data = useQuery({
    enabled: Boolean(season && week && SUPPORTED.includes(league)),
    queryKey: ["history-week", league, season, week],
    queryFn: () => api.get(`/history/week?league=${league}&season=${season}&week=${week}`),
  });

  const rows = useMemo(() => (data.data?.rows ?? []).filter(
    (r) => (!position || r.position === position) && (!market || r.market === market)), [data.data, position, market]);
  // One game at a time, picked from the week's games in kickoff order.
  // Games appear as soon as they're played and graded (results land each
  // morning) - not when the week ends. The rest of this week's games wait
  // behind "show upcoming"; the newest finished game opens first.
  const allGames = data.data?.games ?? [];
  const [showUpcoming, setShowUpcoming] = useState(false);
  const finished = allGames.filter((g) => g.final);
  const games = showUpcoming || !finished.length ? allGames : finished;
  const toPlay = allGames.length - finished.length;
  const [pickedGame, setPickedGame] = useState(null);
  const game = games.find((g) => g.game_id === pickedGame) ?? finished.at(-1) ?? games[0] ?? null;
  const gameRows = useMemo(() => rows.filter((r) => game && r.game_id === game.game_id), [rows, game]);
  const sides = game ? [
    [game.away_abbr ?? gameRows.find((r) => !r.is_home)?.team_abbr, gameRows.filter((r) => !r.is_home)],
    [game.home_abbr ?? gameRows.find((r) => r.is_home)?.team_abbr, gameRows.filter((r) => r.is_home)],
  ] : [];
  const markets = useMemo(() => [...new Set((data.data?.rows ?? []).map((r) => r.market))].sort(), [data.data]);

  const header = (
    <PageHeader overline={meta.short_name} title="Past weeks"
                subtitle="Our projections as they stood before kickoff, next to what happened." />
  );

  if (!SUPPORTED.includes(league)) {
    return (<div>{header}<Card><EmptyState icon={History} title="Player sports only"
              description="Past weeks covers the sports with player projections - NFL, NBA, WNBA, MLB and NHL." /></Card></div>);
  }
  if (weeks.isLoading) return <div>{header}<div className="skeleton h-64 rounded-card" /></div>;
  if (!list.length) {
    return (<div>{header}<Card><EmptyState icon={History} title="Nothing archived yet"
              description="Projections are archived before every game from now on. Earlier weeks can be reconstructed - they'll be labelled as such." /></Card></div>);
  }

  const card = scope === "week" ? data.data?.scorecard : data.data?.season_scorecard;
  return (
    <div className="space-y-4">
      {header}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" aria-label="Earlier week" disabled={idx < 0 || idx >= list.length - 1}
                onClick={() => go(list[idx + 1])}
                className="rounded-md border border-line p-1.5 text-muted hover:text-content disabled:opacity-40">
          <ChevronLeft className="h-4 w-4" />
        </button>
        <select aria-label="Week" value={`${season}-${week}`}
                onChange={(e) => { const [s, w] = e.target.value.split("-").map(Number); go({ season: s, week: w }); }}
                className="rounded-md border border-line bg-canvas px-2 py-1.5 text-sm text-content">
          {list.map((w) => (
            <option key={`${w.season}-${w.week}`} value={`${w.season}-${w.week}`}>
              {w.season} · {w.label ?? `Week ${w.week}`}{w.live ? "" : " (reconstructed)"}
            </option>
          ))}
        </select>
        <button type="button" aria-label="Later week" disabled={idx <= 0} onClick={() => go(list[idx - 1])}
                className="rounded-md border border-line p-1.5 text-muted hover:text-content disabled:opacity-40">
          <ChevronRight className="h-4 w-4" />
        </button>
        {data.data?.kinds?.includes("reconstructed") ? (
          <span className="rounded-md bg-elevated px-2 py-1 text-xs text-muted"
                title="Rebuilt with the information available before each game, by today's model - not archived live.">
            Includes reconstructed projections
          </span>
        ) : null}
      </div>

      {data.isLoading ? <div className="skeleton h-64 rounded-card" /> : data.isError ? (
        <Card><EmptyState icon={History} tone="negative" title="Couldn't load this week" description={data.error?.message} /></Card>
      ) : data.data ? (
        <>
          <div role="radiogroup" aria-label="Scorecard scope" className="inline-flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
            {[["week", "This week"], ["season", "Season to date"]].map(([k, l]) => (
              <button key={k} type="button" role="radio" aria-checked={scope === k} onClick={() => setScope(k)}
                      className={cn("rounded-md px-3 py-1 text-sm font-semibold",
                                    scope === k ? "bg-elevated text-content" : "text-subtle hover:text-content")}>{l}</button>
            ))}
          </div>
          {card ? <Scorecard card={card} title={scope === "week" ? `${data.data.label ?? `Week ${week}`} scorecard` : `${season} season so far`} /> : null}

          <div className="flex flex-wrap items-center gap-1.5">
            {[null, ...[...new Set((data.data?.rows ?? []).map((r) => r.position).filter(Boolean))].sort()].map((p) => (
              <button key={p || "all"} type="button" aria-pressed={position === p} onClick={() => setPosition(p)}
                      className={cn("rounded-full border px-3 py-1 text-xs font-semibold",
                                    position === p ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content")}>
                {p || "All"}
              </button>
            ))}
            <select aria-label="Market" value={market} onChange={(e) => setMarket(e.target.value)}
                    className="ml-auto rounded-md border border-line bg-canvas px-2 py-1 text-xs text-content">
              <option value="">All markets</option>
              {markets.map((m) => <option key={m} value={m}>{marketLabel(m)}</option>)}
            </select>
          </div>

          <GameStrip games={games} selected={game?.game_id} onSelect={setPickedGame} />
          {toPlay > 0 && finished.length ? (
            <button type="button" onClick={() => setShowUpcoming((v) => !v)}
                    className="text-xs font-semibold text-accent-text hover:underline">
              {showUpcoming ? "Hide games still to play" : `${toPlay} more ${toPlay === 1 ? "game" : "games"} still to play this week - show`}
            </button>
          ) : null}

          {game ? (
            <div className="grid gap-4 lg:grid-cols-2">
              {sides.map(([abbr, rs], i) => (
                <Card key={i} className="overflow-hidden">
                  <h3 className="flex items-center justify-between border-b border-line px-4 py-2.5">
                    <span className="type-title">{abbr} {i === 0 ? "(away)" : "(home)"}</span>
                    <span className="tnum text-sm text-muted">
                      {i === 0 ? game.away_score ?? "" : game.home_score ?? ""}
                    </span>
                  </h3>
                  {rs.length ? (
                    <ul className="divide-y divide-line">{rs.map((r) => <ResultRow key={r.id} r={r} />)}</ul>
                  ) : <p className="type-body px-4 py-4">Nothing matches this filter.</p>}
                </Card>
              ))}
            </div>
          ) : <Card><p className="type-body p-4">No games archived for this week.</p></Card>}
        </>
      ) : null}
    </div>
  );
}
