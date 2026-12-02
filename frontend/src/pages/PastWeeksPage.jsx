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
import { Check, ChevronDown, ChevronLeft, ChevronRight, Minus, X } from "lucide-react";

import PageHeader from "../components/layout/PageHeader.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import DirectionTag from "../components/data/DirectionTag.jsx";
import DevPastWeek from "../components/history/DevPastWeek.jsx";
import { api } from "../services/api.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { useUserSettings } from "../hooks/useUserSettings.js";
import { marketLabel } from "../design/icons.js";
import { COPY, GLOSSARY } from "../copy/index.js";
import { cn } from "../utils/cn.js";

// Sports with player projections (backend history/routes.py SUPPORTED).
const SUPPORTED = ["nfl", "nba", "wnba", "mlb", "nhl", "cfb", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl"];

// Results as a marked-up sheet (DESIGN.md, "Results"): a check in Pen Green,
// a cross in Pen Red, a dash in Ink, always with its word for screen readers.
const OUTCOME = {
  hit: { icon: Check, cls: "text-positive", word: "hit" },
  miss: { icon: X, cls: "text-negative", word: "missed" },
  push: { icon: Minus, cls: "text-content", word: GLOSSARY.push.label.toLowerCase() },
  dnp: { icon: Minus, cls: "text-subtle", word: GLOSSARY.dnp.label.toLowerCase() },
  pending: { icon: null, cls: "text-subtle", word: "not played yet" },
};
const PW = COPY.pastWeeks;
const NAV = "inline-flex h-11 w-11 items-center justify-center rounded border border-content text-content hover:bg-elevated disabled:border-line disabled:text-subtle";
const round = (v) => (v == null ? null : Math.round(Number(v) * 10) / 10);

function Chip({ c }) {
  const o = OUTCOME[c.outcome] ?? OUTCOME.pending;
  const Icon = o.icon;
  return (
    <span className="inline-flex items-center gap-1 text-sm">
      <span className="text-content">{marketLabel(c.market)}</span>
      {Icon ? <Icon className={cn("h-4 w-4", o.cls)} strokeWidth={2.5} aria-label={o.word} />
        : <span className="type-agate">{PW.pending}</span>}
    </span>
  );
}

/** Item 25b strip: "Points · Expected 22 · Had 18 · Line 20.5 [OVER] 64%". */
function Detail({ c }) {
  const had = c.outcome === "dnp" ? "Didn't play" : c.actual == null ? "Not played yet" : null;
  const bits = [["Projected", round(c.expected)], had ? null : ["Had", round(c.actual)], c.line != null ? ["Line", c.line] : null]
    .filter(Boolean);
  return (
    <li className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5 text-sm text-muted">
      <span className="font-semibold text-content">{marketLabel(c.market)}</span>
      {bits.map(([label, value]) => (
        <span key={label}><span className="type-agate">{label}</span> <span className="font-mono font-semibold tnum text-content">{value}</span></span>
      ))}
      {had ? <span>{had}</span> : null}
      {c.side ? <DirectionTag direction={c.side} probability={c.chance} /> : null}
    </li>
  );
}

function PlayerCard({ p, onlyTop }) {
  const [open, setOpen] = useState(false);
  const chips = onlyTop ? p.chips.filter((c) => c.top) : p.chips;
  if (!chips.length) return null;
  return (
    <li>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
              className="flex min-h-12 w-full items-center gap-3 py-2.5 pr-1 text-left hover:bg-elevated">
        <div className="min-w-0 flex-1">
          <p className="flex min-w-0 items-baseline gap-2">
            <span className="type-row truncate">{p.name}</span>
            <span className="type-agate">{p.team_abbr}</span>
          </p>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">{chips.map((c) => <Chip key={c.market} c={c} />)}</div>
        </div>
        <ChevronDown className={cn("h-4 w-4 shrink-0 text-subtle transition-transform", open && "rotate-180")} strokeWidth={1.75} aria-hidden="true" />
      </button>
      {open ? <ul className="space-y-1.5 pb-3">{chips.map((c) => <Detail key={c.market} c={c} />)}</ul> : null}
    </li>
  );
}

function Summary({ data, showAll }) {
  const t = showAll ? data.summary.all : data.summary.top;
  const what = showAll ? PW.allProjections : data.top_label;
  const status = data.status.in_progress ? PW.stillToFinish(data.status.in_progress) : COPY.sheet.final;
  return (
    <div className="space-y-1">
      <p className="type-agate flex flex-wrap gap-x-4"><span>{data.label}</span><span>{status}</span></p>
      {t.n === 0 ? (
        <p className="type-row">{PW.noResults}</p>
      ) : (
        // The record leads, and always carries its sample size (DESIGN.md, "Pages").
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <p className="type-stat">{PW.record(t.hits, t.n)}</p>
          <p className="text-[0.9375rem] text-muted">{t.small ? PW.tooEarly(what) : PW.hit(what, Math.round((100 * t.hits) / t.n))}</p>
        </div>
      )}
    </div>
  );
}

function WeekPicker({ list, idx, go, season, week }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <button type="button" aria-label="Earlier week" disabled={idx < 0 || idx >= list.length - 1}
              onClick={() => go(list[idx + 1])} className={NAV}>
        <ChevronLeft className="h-4 w-4" strokeWidth={1.75} />
      </button>
      <select aria-label="Week" value={`${season}-${week}`}
              onChange={(e) => { const [s, w] = e.target.value.split("-").map(Number); go({ season: s, week: w }); }}
              className="h-11 rounded border border-content bg-canvas px-2 text-base font-semibold text-content">
        {list.map((w) => (
          <option key={`${w.season}-${w.week}`} value={`${w.season}-${w.week}`}>
            {w.label ?? `Week ${w.week}`}{w.live ? "" : " (rebuilt)"}
          </option>
        ))}
      </select>
      <button type="button" aria-label="Later week" disabled={idx <= 0} onClick={() => go(list[idx - 1])} className={NAV}>
        <ChevronRight className="h-4 w-4" strokeWidth={1.75} />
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

  const header = <PageHeader overline={meta.short_name} title={COPY.nav.pastWeeks} subtitle={PW.subtitle} />;
  const note = (title, text) => (
    <div className="border-t-[1.5px] border-line-strong py-4">
      <p className="type-row">{title}</p>
      {text ? <p className="type-body mt-1 text-sm">{text}</p> : null}
    </div>
  );

  if (!SUPPORTED.includes(league)) return <div>{header}{note(PW.playersOnly, PW.playersOnlyHint)}</div>;
  if (weeks.isLoading) return <div>{header}<div className="skeleton h-64" /></div>;
  if (!list.length) return <div>{header}{note(PW.nothingYet, PW.nothingYetHint)}</div>;

  return (
    <div className="max-w-3xl space-y-6">
      {header}
      <WeekPicker list={list} idx={idx} go={go} season={season} week={week} />
      {dev ? <DevPastWeek league={league} season={season} week={week} /> : data.isLoading ? (
        <div className="skeleton h-64" />
      ) : data.isError ? (
        note(PW.loadFailed, data.error?.message)
      ) : data.data ? (
        <>
          <div className="space-y-2 border-y-[1.5px] border-line-strong py-4">
            <Summary data={data.data} showAll={showAll} />
            <div className="flex flex-wrap items-center gap-x-4">
              <button type="button" onClick={toggleAll} aria-pressed={showAll}
                      className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
                {showAll ? PW.showTop(data.data.top_label) : PW.showAll}
              </button>
              {data.data.reconstructed ? <span className="type-agate">{PW.rebuilt}</span> : null}
            </div>
          </div>
          {games.length ? games.map((g) => (
            <section key={g.game_id} aria-label={`${g.away_abbr} at ${g.home_abbr}`} className="min-w-0">
              <SectionHead title={
                <span className="font-mono tnum">
                  {g.away_abbr} {g.final ? g.away_score : ""} <span className="font-normal text-subtle">@</span> {g.home_abbr} {g.final ? g.home_score : ""}
                </span>} note={g.final ? COPY.sheet.final : PW.notFinal} />
              <ul className="divide-y divide-line border-b border-line">{g.shown.map((p) => <PlayerCard key={p.player_id} p={p} onlyTop={!showAll} />)}</ul>
            </section>
          )) : note(showAll ? PW.noneAll : PW.noneTop(data.data.top_label), showAll ? null : PW.noneTopHint)}
        </>
      ) : null}
    </div>
  );
}
