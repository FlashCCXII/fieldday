// src/pages/PastWeeksPage.jsx - /past-weeks (items 18, 23e).
//
// The question: "How did the model do this week?" The answer first - "Our Top
// Picks hit 14 of 22" - then one card per player, grouped by game, each stat
// a chip: hit, missed, didn't play. Tap a card for what we expected, what
// happened, the line and the chance we gave. Leads with the Top Picks we
// featured at the time (the archive's snapshots, never recomputed); "Show all
// players" opens the rest. No acronyms or internal counts here: the technical
// scorecard is dev mode (admins, Settings > Developer), served by an
// admin-only endpoint.

import React, { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronLeft, ChevronRight, History, Minus, X } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import DevPastWeek from "../components/history/DevPastWeek.jsx";
import { api } from "../services/api.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { useUserSettings } from "../hooks/useUserSettings.js";
import { SidePill } from "../components/picks/StatStrip.jsx";
import { marketLabel } from "../design/icons.js";
import { COPY, GLOSSARY } from "../copy/index.js";
import { cn } from "../utils/cn.js";

// Sports with player projections (backend history/routes.py SUPPORTED).
const SUPPORTED = ["nfl", "nba", "wnba", "mlb", "nhl", "cfb", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl"];

const OUTCOME = {
  hit: { icon: Check, cls: "border-positive/30 bg-positive/10 text-positive", word: "hit" },
  miss: { icon: X, cls: "border-negative/30 bg-negative/10 text-negative", word: "missed" },
  push: { icon: Minus, cls: "border-line bg-elevated text-muted", word: GLOSSARY.push.label.toLowerCase() },
  dnp: { icon: Minus, cls: "border-line bg-elevated text-subtle", word: GLOSSARY.dnp.label.toLowerCase() },
  pending: { icon: null, cls: "border-line border-dashed text-subtle", word: "not played yet" },
};
const round = (v) => (v == null ? null : Math.round(Number(v) * 10) / 10);

function Chip({ c }) {
  const o = OUTCOME[c.outcome] ?? OUTCOME.pending;
  const Icon = o.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-semibold", o.cls)}>
      {marketLabel(c.market)}
      {Icon ? <Icon className="h-3 w-3" aria-label={o.word} /> : null}
    </span>
  );
}

/** Item 25b strip: "Points · Expected 22 · Had 18 · Line 20.5 [OVER] 64%". */
function Detail({ c }) {
  const had = c.outcome === "dnp" ? "Didn't play" : c.actual == null ? "Not played yet" : null;
  const bits = [["Projected", round(c.expected)], had ? null : ["Had", round(c.actual)], c.line != null ? ["Line", c.line] : null]
    .filter(Boolean);
  return (
    <li className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm text-muted">
      <span className="font-semibold text-content">{marketLabel(c.market)}</span>
      {bits.map(([label, value]) => (
        <span key={label}><span aria-hidden="true" className="mr-2 text-subtle">·</span>{label} <span className="tnum font-semibold text-content">{value}</span></span>
      ))}
      {had ? <span><span aria-hidden="true" className="mr-2 text-subtle">·</span>{had}</span> : null}
      {c.side ? <SidePill direction={c.side} /> : null}
      {c.side && c.chance != null ? <span className="tnum text-xs font-semibold text-accent-text">{c.chance}%</span> : null}
    </li>
  );
}

function PlayerCard({ p, onlyTop }) {
  const [open, setOpen] = useState(false);
  const chips = onlyTop ? p.chips.filter((c) => c.top) : p.chips;
  if (!chips.length) return null;
  return (
    <li className="border-t border-line first:border-t-0">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
              className="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-elevated/50">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-content">
            {p.name} <span className="text-xs font-normal text-subtle">· {p.team_abbr}</span>
          </p>
          <div className="mt-1 flex flex-wrap gap-1">{chips.map((c) => <Chip key={c.market} c={c} />)}</div>
        </div>
        <ChevronDown className={cn("h-4 w-4 shrink-0 text-subtle transition-transform", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open ? <ul className="space-y-1 px-4 pb-3">{chips.map((c) => <Detail key={c.market} c={c} />)}</ul> : null}
    </li>
  );
}

function Summary({ data, showAll }) {
  const t = showAll ? data.summary.all : data.summary.top;
  const what = showAll ? "Our projections" : `Our ${data.top_label}`;
  const status = data.status.in_progress
    ? `${data.status.in_progress} ${data.status.in_progress === 1 ? "game" : "games"} still to finish`
    : "Final";
  return (
    <div className="space-y-1">
      <p className="text-xs font-semibold uppercase tracking-wider text-subtle">{data.label} · {status}</p>
      {t.n === 0 ? (
        <p className="type-row text-content">No results yet - check back after the games.</p>
      ) : t.small ? (
        <p className="type-row text-content">
          Too early to call: {t.hits} of {t.n} hit so far.
        </p>
      ) : (
        <p className="type-row text-content">{what} hit {t.hits} of {t.n}.</p>
      )}
    </div>
  );
}

function WeekPicker({ list, idx, go, season, week }) {
  return (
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
            {w.label ?? `Week ${w.week}`}{w.live ? "" : " (rebuilt)"}
          </option>
        ))}
      </select>
      <button type="button" aria-label="Later week" disabled={idx <= 0} onClick={() => go(list[idx - 1])}
              className="rounded-md border border-line p-1.5 text-muted hover:text-content disabled:opacity-40">
        <ChevronRight className="h-4 w-4" />
      </button>
    </div>
  );
}

export default function PastWeeksPage({ league }) {
  const meta = useLeagueMeta(league);
  const [params, setParams] = useSearchParams();
  const { settings } = useUserSettings();
  const dev = settings.dev_mode && settings.can_use_dev_mode;
  const showAll = params.get("all") === "1";

  const weeks = useQuery({
    enabled: SUPPORTED.includes(league),
    queryKey: ["history-weeks", league],
    queryFn: () => api.get(`/history/weeks?league=${league}`),
  });
  const list = weeks.data ?? [];
  const fallback = list.find((w) => w.settled > 0) ?? list[0];
  const asked = list.find((w) => w.season === Number(params.get("season")) && w.week === Number(params.get("week")));
  const season = (asked ?? fallback)?.season;
  const week = (asked ?? fallback)?.week;
  const idx = list.findIndex((w) => w.season === season && w.week === week);
  const go = (w) => w && setParams({ season: String(w.season), week: String(w.week), ...(showAll ? { all: "1" } : {}) },
                                   { replace: true });
  const toggleAll = () => {
    const next = new URLSearchParams(params);
    if (showAll) next.delete("all"); else next.set("all", "1");
    setParams(next, { replace: true });
  };

  const data = useQuery({
    enabled: Boolean(season && week && SUPPORTED.includes(league) && !dev),
    queryKey: ["history-week", league, season, week],
    queryFn: () => api.get(`/history/week?league=${league}&season=${season}&week=${week}`),
  });
  const games = useMemo(() => (data.data?.games ?? []).map((g) => ({
    ...g, shown: showAll ? g.players : g.players.filter((p) => p.top),
  })).filter((g) => g.shown.length), [data.data, showAll]);

  const header = <PageHeader overline={meta.short_name} title={COPY.nav.pastWeeks}
                             subtitle="What we expected before each game, next to what happened." />;

  if (!SUPPORTED.includes(league)) {
    return (<div>{header}<Card><EmptyState icon={History} title="Player sports only"
              description="Past Weeks covers the sports with player projections - NFL, NBA, WNBA, MLB and NHL." /></Card></div>);
  }
  if (weeks.isLoading) return <div>{header}<div className="skeleton h-64 rounded-card" /></div>;
  if (!list.length) {
    return (<div>{header}<Card><EmptyState icon={History} title="Nothing to look back on yet"
              description="Every projection is saved before its game. Check back after this week's games." /></Card></div>);
  }

  return (
    <div className="space-y-4">
      {header}
      <WeekPicker list={list} idx={idx} go={go} season={season} week={week} />
      {dev ? <DevPastWeek league={league} season={season} week={week} /> : data.isLoading ? (
        <div className="skeleton h-64 rounded-card" />
      ) : data.isError ? (
        <Card><EmptyState icon={History} tone="negative" title="Couldn't load this week" description={data.error?.message} /></Card>
      ) : data.data ? (
        <>
          <Card className="space-y-3 p-4">
            <Summary data={data.data} showAll={showAll} />
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <button type="button" onClick={toggleAll} aria-pressed={showAll}
                      className="font-semibold text-accent-text hover:underline">
                {showAll ? `Show ${data.data.top_label} only` : "Show all players"}
              </button>
              {data.data.reconstructed ? (
                <span className="text-subtle" title="Rebuilt afterwards from what was known before each game, by today's model.">
                  Some projections were rebuilt afterwards.
                </span>
              ) : null}
            </div>
          </Card>
          {games.length ? games.map((g) => (
            <Card key={g.game_id} className="overflow-hidden">
              <h3 className="tnum flex items-center justify-between border-b border-line px-4 py-2.5 text-sm font-semibold text-content">
                <span>{g.away_abbr} {g.final ? g.away_score : ""} <span className="text-subtle">@</span> {g.home_abbr} {g.final ? g.home_score : ""}</span>
                <span className="text-xs font-normal text-subtle">{g.final ? "Final" : "Not final"}</span>
              </h3>
              <ul>{g.shown.map((p) => <PlayerCard key={p.player_id} p={p} onlyTop={!showAll} />)}</ul>
            </Card>
          )) : (
            <Card><EmptyState icon={History} title={showAll ? "No projections this week" : `No ${data.data.top_label} this week`}
                              description={showAll ? "" : "Tap \"Show all players\" to see everything we projected."} /></Card>
          )}
        </>
      ) : null}
    </div>
  );
}
