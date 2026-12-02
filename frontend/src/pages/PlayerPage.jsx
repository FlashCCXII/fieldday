// src/pages/PlayerPage.jsx - /players/:league/:id (item 19).
//
// One player: team, position, role, injury status, the next opponent and how
// that defence plays his position (NFL), the projection with its over/under
// call at the posted line, and the last 10 games against that line. Stable URL
// so the slip, history and shares can link here. "Open matchup" takes you to
// the full projection overlay for every market.

import React, { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { ScrollRow } from "../components/filters/FilterBar.jsx";
import { chipClass } from "../components/filters/chip.js";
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
import { formatDay } from "../utils/games.js";
import { sheetTime } from "../utils/sheet.js";
import { COPY } from "../copy/index.js";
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
      <div className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-3">
        <div className="border-t-[3px] border-line pt-2">
          <p className="type-agate">{COPY.strip.expected}</p>
          <p className="type-stat">{projected ?? "—"}</p>
        </div>
        <div className="border-t-[3px] border-line pt-2">
          <p className="type-agate">
            {ed.isCustom ? "Your line" : posted != null ? `Line (${base.postedLines[0].book_name})` : "Projected line"}
          </p>
          <LineStepper id="player-line" label="Line" size="sm" value={ed.line} onChange={ed.setLine}
                       ladder={base.ladder} invalid={ed.line !== "" && ed.value == null} className="mt-1" />
          {ed.isCustom ? (
            <button type="button" onClick={ed.reset} className="mt-1 inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
              Reset to posted line ({posted})
            </button>
          ) : null}
        </div>
        <div className={cn("border-t-[3px] pt-2", call === "OVER" ? "border-over" : call === "UNDER" ? "border-under" : "border-line")}>
          <p className="type-agate">Chance<InfoTip term="likelihood" /></p>
          <p className={cn("type-stat", call === "OVER" ? "text-over" : call === "UNDER" ? "text-under" : null)} data-testid="player-chance">
            {call ? `${call === "OVER" ? "Over" : "Under"} ${Math.round(Math.max(priced.pOver, priced.pUnder))}%` : "—"}
          </p>
        </div>
      </div>
      <LineGapNotice projected={projected} postedLine={posted} sd={sdFromBounds(projected, base.data?.upper_bound)} />
      {ed.value != null ? (
        <div className="flex flex-wrap gap-2">
          <Button variant={call === "OVER" ? "primary" : "secondary"} onClick={() => add("OVER")}>Add Over {ed.value}</Button>
          <Button variant={call === "UNDER" ? "primary" : "secondary"} onClick={() => add("UNDER")}>Add Under {ed.value}</Button>
        </div>
      ) : null}
      <RecentGamesChart games={base.data?.recent_games} line={ed.value} />
    </div>
  );
}

// Which side of that game's line he finished on, in its pen (direction, not a result).
const RESULT = { OVER: ["Over", "text-over"], UNDER: ["Under", "text-under"], PUSH: ["Push", "text-subtle"] };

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
        <h2 className="type-section">{COPY.player.vsLine(games.length)}</h2>
        {summary.length > 1 ? (
          <select aria-label="Book" value={chosen} onChange={(e) => setBook(e.target.value)}
                  className="min-h-11 rounded border border-content bg-canvas px-2 text-base text-content">
            {summary.map((t) => <option key={t.book} value={t.book}>{t.book_name}</option>)}
          </select>
        ) : null}
      </div>
      {tally ? (
        <p className="mb-2 flex flex-wrap items-baseline gap-x-4 text-[0.9375rem]">
          <span><span className="text-over">Over</span> <span className="font-mono font-semibold tnum">{tally.over}</span></span>
          <span><span className="text-under">Under</span> <span className="font-mono font-semibold tnum">{tally.under}</span></span>
          {tally.push ? <span>Push <span className="font-mono font-semibold tnum">{tally.push}</span></span> : null}
          <span className="type-agate">vs {tally.book_name === "Projected line" ? "our projected line" : tally.book_name}</span>
        </p>
      ) : null}
      <ul className="divide-y divide-line border-y border-line text-sm">
        {games.map((g) => {
          const l = lineFor(g);
          const [mark, tone] = RESULT[l?.result] ?? ["–", "text-subtle"];
          return (
            <li key={g.game_id} className="flex min-h-11 items-center gap-3 py-1.5">
              <span className="type-agate w-24 shrink-0">{formatDay(g.date, true)}</span>
              {/* The matchup only where there's room: on a phone the date, line and result matter more. */}
              <span className="type-table hidden min-w-0 flex-1 truncate sm:block">{g.matchup}</span>
              <span className="flex-1 sm:hidden" />
              <span className="w-24 text-right font-mono text-sm tnum">
                {l ? (<>{l.line}{l.projected ? <span className="type-agate ml-1">ours</span> : null}</>) : "—"}
              </span>
              <span className="w-12 text-right font-mono font-semibold tnum text-content">{g.dnp ? "DNP" : g.actual ?? "—"}</span>
              <span className={cn("w-12 text-right text-sm font-semibold", tone)}>{g.dnp ? "" : mark}</span>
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

  if (q.isLoading) return <div className="space-y-6" aria-hidden="true"><div className="skeleton h-20" /><div className="skeleton h-64" /></div>;
  if (q.isError || !d) return <EmptyState tone="negative" title={COPY.player.loadFailed} description={q.error?.message} />;
  const p = d.player;
  const m = d.matchup;
  return (
    <div className="max-w-3xl space-y-8">
      <header className="space-y-2">
        <h1 className="type-title">{p.name}</h1>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.9375rem] text-muted">
          {p.team_abbr ? <TeamBadge brand={p.team_color ? { abbr: p.team_abbr, color: p.team_color } : null} abbr={p.team_abbr} size="sm" /> : null}
          {p.team_id ? (
            <Link to={`/teams/${league}/${p.team_id}`} className="font-semibold text-accent-text hover:underline">
              {p.team_name || p.team_abbr}
            </Link>
          ) : <span>{COPY.player.noTeam}</span>}
          {p.position ? <span className="type-agate">{p.position}</span> : null}
          {d.role ? <span className="type-agate">{d.role}</span> : null}
          <InjuryTag status={p.injury_status} />
        </p>
      </header>

      {m ? (
        <section aria-labelledby="next-game" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b-[1.5px] border-line-strong pb-2">
            <h2 id="next-game" className="type-section flex items-center gap-2">
              <TeamBadge brand={m.away_brand} abbr={m.away_team_abbr} size="sm" />
              <span>{m.away_team_abbr} <span className="font-normal text-subtle">@</span> {m.home_team_abbr}</span>
              <TeamBadge brand={m.home_brand} abbr={m.home_team_abbr} size="sm" />
            </h2>
            <span className="type-agate">{sheetTime(m)}</span>
          </div>
          <Link to={`/matchups/${league}/${m.game_id}?player=${encodeURIComponent(p.id)}`}
                className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
            {COPY.player.everyMarket}
          </Link>
          {d.defense_context ? (
            <div className="border-l-[3px] border-line pl-3 text-[0.9375rem]">
              <p className="text-content">vs {d.opponent?.abbr}: {d.defense_context.text}</p>
              {d.defense_context.adjusted_note ? <p className="type-agate mt-0.5">{d.defense_context.adjusted_note}</p> : null}
            </div>
          ) : null}
          {d.props?.length ? (
            <div className="border-b border-line">
              <ScrollRow label="Market">
                {d.props.map((k) => (
                  <button key={k} type="button" aria-pressed={chosen === k} onClick={() => setMarket(k)} className={chipClass(chosen === k)}>
                    {marketLabel(k)}
                  </button>
                ))}
              </ScrollRow>
            </div>
          ) : null}
          {chosen ? <Projection league={league} info={p} detail={d} market={chosen} /> : null}
          {chosen ? <div className="pt-4"><LineHistory league={league} id={p.id} market={chosen} /></div> : null}
        </section>
      ) : (
        <EmptyState title={COPY.player.noGame} />
      )}
    </div>
  );
}
