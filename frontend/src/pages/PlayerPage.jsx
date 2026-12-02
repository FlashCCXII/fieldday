// src/pages/PlayerPage.jsx - /players/:league/:id (item 19).
//
// One player: team, position, role, injury status, the next opponent and how
// that defence plays his position (NFL), the projection with its over/under
// call at the posted line, and the last 10 games against that line. Stable URL
// so the slip, history and shares can link here. "Open matchup" takes you to
// the full projection overlay for every market.

import React, { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { AlertCircle, ArrowRight } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PlayerAvatar from "../components/data/PlayerAvatar.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import RecentGamesChart from "../components/data/RecentGamesChart.jsx";
import { InjuryTag } from "./PlayersPage.jsx";
import { useLineHistory, usePlayerDetail } from "../hooks/useHub.js";
import { usePricedLine } from "../hooks/useProjections.js";
import { useEditableLine } from "../hooks/useEditableLine.js";
import { useDebounced } from "../hooks/useDebounced.js";
import LineStepper from "../components/data/LineStepper.jsx";
import { priceLine } from "../utils/lines.js";
import InfoTip from "../components/ui/InfoTip.jsx";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import { marketLabel } from "../design/icons.js";
import { formatDay, formatStart } from "../utils/games.js";
import { cn } from "../utils/cn.js";
import { useEnsureBackTarget } from "../utils/navigation.js";
import LineGapNotice from "../components/data/LineGapNotice.jsx";
import { sdFromBounds } from "../utils/lineGap.js";

function Projection({ league, info, detail, market }) {
  const slip = useBetSlip();
  const m = detail.matchup;
  const subject = useMemo(() => ({ id: info.id }), [info.id]);
  const opponent = useMemo(() => (detail.opponent ? { id: detail.opponent.id } : null), [detail.opponent]);
  const common = { league, mode: "player", subject, opponent, isHome: detail.is_home, propType: market,
                   gameId: m?.game_id };
  // Posted line, fair line, ladder: one request per player and market.
  const base = usePricedLine({ ...common, line: null, direction: "OVER", enabled: Boolean(m) });
  const posted = base.postedLines?.[0]?.line ?? null;
  // The user's line (23b): editable, follows refreshes until edited, then
  // stays put; same pricing path as the matchup screen (usePricedLine).
  const ed = useEditableLine({ posted, fair: base.fairLine, resetKey: `${info.id}:${market}` });
  const debounced = useDebounced(ed.line, 350);
  const priced = usePricedLine({ ...common, line: priceLine(ed.line, debounced), direction: "OVER",
                                 enabled: Boolean(m) && ed.value != null });
  const projected = base.data?.projected_stat;
  const call = priced.pOver == null ? null : priced.pOver >= 50 ? "OVER" : "UNDER";

  const add = (direction) => slip.add({
    league, gameId: m.game_id, gameDate: m.game_date ?? null,
    matchupLabel: `${m.away_team_abbr} @ ${m.home_team_abbr}`, kind: "player",
    subjectId: info.id, subjectName: info.name, teamId: info.team_id, teamAbbr: info.team_abbr,
    teamBrand: null, teamColor: info.team_color ?? null, headshotUrl: info.headshot_url ?? null,
    opponentTeamId: detail.opponent?.id, isHome: detail.is_home, prop: market,
    projected: projected ?? null, line: String(ed.value), postedLine: posted, direction,
  });

  if (!m) return null;
  if (base.isLoading) return <div className="skeleton h-48 rounded-card" />;
  if (base.isError) return <p className="text-sm text-muted">No projection for this market yet.</p>;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        <div className="rounded-lg border border-line p-3">
          <p className="text-2xs text-subtle">We expect</p>
          <p className="type-stat-lg tnum text-content">{projected ?? "—"}</p>
        </div>
        <div className="rounded-lg border border-line p-3">
          <p className="text-2xs text-subtle">
            {ed.isCustom ? "Your line" : posted != null ? `Line (${base.postedLines[0].book_name})` : "Projected line"}
          </p>
          <LineStepper id="player-line" label="Line" size="sm" value={ed.line} onChange={ed.setLine}
                       ladder={base.ladder} invalid={ed.line !== "" && ed.value == null} className="mt-1" />
          {ed.isCustom ? (
            <button type="button" onClick={ed.reset} className="mt-1 block text-2xs font-semibold text-accent-text hover:underline">
              Reset to posted line ({posted})
            </button>
          ) : null}
        </div>
        <div className={cn("rounded-lg border p-3", call ? "border-accent/40 bg-accent/5" : "border-line")}>
          <p className="text-2xs text-subtle">Chance<InfoTip term="likelihood" /></p>
          <p className="type-stat-lg tnum text-content" data-testid="player-chance">
            {call ? `${call === "OVER" ? "Over" : "Under"} ${Math.round(Math.max(priced.pOver, priced.pUnder))}%` : "—"}
          </p>
        </div>
      </div>
      <LineGapNotice projected={projected} postedLine={posted} sd={sdFromBounds(projected, base.data?.upper_bound)} />
      {ed.value != null ? (
        <div className="flex gap-2">
          <Button size="sm" variant={call === "OVER" ? "primary" : "secondary"} onClick={() => add("OVER")}>Add over {ed.value}</Button>
          <Button size="sm" variant={call === "UNDER" ? "primary" : "secondary"} onClick={() => add("UNDER")}>Add under {ed.value}</Button>
        </div>
      ) : null}
      <RecentGamesChart games={base.data?.recent_games} line={ed.value} />
    </div>
  );
}

const RESULT = { OVER: ["O", "text-positive"], UNDER: ["U", "text-negative"], PUSH: ["P", "text-subtle"] };

/**
 * His last games in this market against the line each book posted before
 * that game - or, where no book's line was fetched, our projected line,
 * labelled as such. Pick a book to read its record.
 */
function LineHistory({ league, id, market }) {
  const q = useLineHistory(league, id, market);
  const [book, setBook] = useState("");
  const games = q.data?.games ?? [];
  const summary = q.data?.summary ?? [];
  if (q.isLoading) return <div className="skeleton h-32 rounded-card" />;
  if (!games.length) return <p className="text-sm text-muted">No finished games with a line yet in this market.</p>;
  const chosen = book || summary[0]?.book || "";
  const lineFor = (g) => {
    const b = g.books.find((x) => x.book === chosen) ?? (chosen ? null : g.books[0]);
    if (b) return { line: b.line, result: b.result, label: b.book_name, projected: false };
    if (g.projected_line && (chosen === "projected" || !g.books.length))
      return { line: g.projected_line.line, result: g.projected_line.result, label: "Projected line", projected: true };
    return null;
  };
  const tally = summary.find((t) => t.book === chosen);
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="text-2xs font-semibold uppercase tracking-wider text-subtle">Against the line, last {games.length} games</p>
        {summary.length > 1 ? (
          <select aria-label="Book" value={chosen} onChange={(e) => setBook(e.target.value)}
                  className="rounded-md border border-line bg-canvas px-2 py-1 text-xs text-content">
            {summary.map((t) => <option key={t.book} value={t.book}>{t.book_name}</option>)}
          </select>
        ) : null}
      </div>
      {tally ? (
        <p className="tnum mb-2 text-sm text-content">
          Over {tally.over} · Under {tally.under}{tally.push ? ` · Push ${tally.push}` : ""}
          <span className="ml-1 text-xs text-muted">vs {tally.book_name === "Projected line" ? "our projected line" : tally.book_name}</span>
        </p>
      ) : null}
      <ul className="divide-y divide-line text-sm">
        {games.map((g) => {
          const l = lineFor(g);
          const [mark, tone] = RESULT[l?.result] ?? ["–", "text-subtle"];
          return (
            <li key={g.game_id} className="flex items-center gap-3 py-1.5">
              <span className="tnum w-20 text-xs text-subtle">{formatDay(g.date, true)}</span>
              <span className="min-w-0 flex-1 truncate text-xs text-muted">{g.matchup}</span>
              <span className="tnum w-24 text-right text-xs">
                {l ? (<>{l.line}{l.projected ? <span className="ml-1 text-2xs text-subtle">projected line</span> : null}</>) : "—"}
              </span>
              <span className="tnum w-12 text-right font-semibold text-content">{g.dnp ? "DNP" : g.actual ?? "—"}</span>
              <span className={cn("w-4 text-center text-xs font-bold", tone)}>{g.dnp ? "" : mark}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export default function PlayerPage() {
  const { league, id } = useParams();
  useEnsureBackTarget("/players");
  const q = usePlayerDetail(league, id);
  // ?market= opens a stat directly (Hot & Cold cards link here with one).
  const [params] = useSearchParams();
  const [market, setMarket] = useState(params.get("market"));
  const d = q.data;
  useEffect(() => { setMarket(params.get("market")); }, [league, id]); // eslint-disable-line react-hooks/exhaustive-deps
  const chosen = (market && (!d?.props || d.props.includes(market)) ? market : null) ?? d?.default_market;

  if (q.isLoading) return <div className="space-y-4"><div className="skeleton h-28 rounded-card" /><div className="skeleton h-64 rounded-card" /></div>;
  if (q.isError || !d) {
    return <Card><EmptyState icon={AlertCircle} tone="negative" title="Couldn't load this player" description={q.error?.message} /></Card>;
  }
  const p = d.player;
  const m = d.matchup;
  return (
    <div className="space-y-4">
      <Card className="flex items-center gap-4 p-4">
        <PlayerAvatar name={p.name} headshotUrl={p.headshot_url} teamColor={p.team_color} size="lg" />
        <div className="min-w-0 flex-1">
          <h1 className="font-display text-display-sm uppercase tracking-wide text-content">{p.name}</h1>
          <p className="type-meta mt-0.5 flex flex-wrap items-center gap-2">
            {p.position ? <span>{p.position}</span> : null}
            {p.team_id ? (
              <Link to={`/teams/${league}/${p.team_id}`} className="font-semibold text-accent-text hover:underline">
                {p.team_name || p.team_abbr}
              </Link>
            ) : <span>No current team</span>}
            {d.role ? <span className="rounded bg-elevated px-1.5 text-2xs font-semibold text-muted">{d.role}</span> : null}
            <InjuryTag status={p.injury_status} />
          </p>
        </div>
      </Card>

      {m ? (
        <Card className="space-y-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <TeamBadge brand={m.away_brand} abbr={m.away_team_abbr} size="sm" />
              <span className="text-sm font-semibold text-content">{m.away_team_abbr} @ {m.home_team_abbr}</span>
              <TeamBadge brand={m.home_brand} abbr={m.home_team_abbr} size="sm" />
              <span className="type-meta">{formatStart(m, true)}</span>
            </div>
            <Link to={`/matchups/${league}/${m.game_id}?player=${encodeURIComponent(p.id)}`}
                  className="inline-flex items-center gap-1 text-sm font-semibold text-accent-text hover:underline">
              Every market <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
          {d.defense_context ? (
            <div className="rounded-lg border border-line bg-surface px-3 py-2 text-sm">
              <p className="text-content">vs {d.opponent?.abbr}: {d.defense_context.text}</p>
              {d.defense_context.adjusted_note ? <p className="mt-0.5 text-xs text-muted">{d.defense_context.adjusted_note}</p> : null}
            </div>
          ) : null}
          {d.props?.length ? (
            <div className="-mx-1 flex gap-1 overflow-x-auto px-1" role="group" aria-label="Market">
              {d.props.map((k) => (
                <button key={k} type="button" aria-pressed={chosen === k} onClick={() => setMarket(k)}
                        className={cn("shrink-0 rounded-full border px-3 py-1 text-xs font-semibold",
                                      chosen === k ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content")}>
                  {marketLabel(k)}
                </button>
              ))}
            </div>
          ) : null}
          {chosen ? <Projection league={league} info={p} detail={d} market={chosen} /> : null}
          {chosen ? <div className="border-t border-line pt-4"><LineHistory league={league} id={p.id} market={chosen} /></div> : null}
        </Card>
      ) : (
        <Card className="p-4"><p className="type-body">No upcoming game on the schedule.</p></Card>
      )}
    </div>
  );
}
