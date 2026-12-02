// src/pages/HomePage.jsx - "Today's sheet" (DESIGN.md, "Pages").
//
//   the date and how fresh the numbers are (and a note if results are late)
//   sport tabs
//   Play of the Day, its own card
//   Top plays     the marked rows
//   Form          the strongest Hot & Cold lines
//   Games         the next week's games, by league
//   Your picks    signed-in users only
//
// Phone: one column in that order. Desktop: Play of the Day, Top plays and
// Games on the left, Form and Your picks beside them (same DOM order, placed
// by the grid). Each section loads on its own, so one slow
// query never holds up the page.

import React, { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";

import SectionHead from "../components/sheet/SectionHead.jsx";
import PlayRow, { PlayHeads } from "../components/sheet/PlayRow.jsx";
import PlayOfTheDay from "../components/sheet/PlayOfTheDay.jsx";
import FormLine from "../components/sheet/FormLine.jsx";
import GameRow from "../components/data/GameRow.jsx";
import DirectionTag from "../components/data/DirectionTag.jsx";
import { SportChips } from "../components/filters/FilterBar.jsx";
import { ComparePanel, RecordLine } from "../components/picks/PickRecord.jsx";
import { useLeagues } from "../hooks/useLeagues.js";
import { useAllTopPicks, usePlayOfDay, useStatus, useTrends, useUpcomingAll } from "../hooks/useHub.js";
import { useBets } from "../hooks/useBets.js";
import { useNow } from "../hooks/useNow.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { marketLabel } from "../design/icons.js";
import { pickStats } from "../utils/pickStats.js";
import { windowOf } from "../utils/trends.js";
import { startDate } from "../utils/games.js";
import { dateline, homePlays, joinNames, lateLeagues, minutesSince } from "../utils/sheet.js";
import { cn } from "../utils/cn.js";
import { COPY } from "../copy/index.js";

const C = COPY.sheet;
const PLAYS = 8;
const FORM_PHONE = 4;
const FORM_DESKTOP = 6;
const GAMES_ALL = 12;
const GAMES_PER_LEAGUE = 3;

function Rows({ n, tall = false }) {
  return (
    <ul className="divide-y divide-line" aria-hidden="true">
      {Array.from({ length: n }, (_, i) => (
        <li key={i} className="py-2.5"><div className={cn("skeleton", tall ? "h-10" : "h-7")} /></li>
      ))}
    </ul>
  );
}

function Note({ children }) {
  return <p className="type-body py-3 text-sm">{children}</p>;
}

/** Play of the Day in the play row's shape, so it can lead the list. */
function potdAsPick(p, teamColor) {
  return {
    league: p.league, game_id: p.game_id, game_date: p.game_date, matchup: p.matchup,
    player_id: p.player_id, player_name: p.player_name, position: p.position, team_abbr: p.team_abbr,
    team_color: teamColor ?? null, is_home: p.is_home, opponent_team_id: p.opponent_team_id,
    prop: p.market, line: p.line, direction: p.side, projected: p.projected, recent_avg: p.recent_avg,
    probability: p.chance, line_book: p.line_book, status: p.status,
  };
}

function Dateline({ computedAt, now }) {
  const status = useStatus();
  const { leagues } = useLeagues();
  const mins = minutesSince(computedAt, now);
  const names = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  const late = lateLeagues(status.data, now).map((id) => names[id] ?? id.toUpperCase());
  return (
    <header className="mb-4 space-y-1">
      <p className="type-agate flex justify-between gap-3">
        <span>{dateline(now)}</span>
        {/* Older than a day isn't a real build time (an aged cache row), so say nothing. */}
        {mins != null && mins < 1440 ? <span>{C.updated(mins)}</span> : null}
      </p>
      <h1 className="type-title">{C.title}</h1>
      {late.length ? (
        <p role="status" className="flex items-baseline gap-1.5 pt-1 text-sm font-medium text-warning">
          <span aria-hidden="true" className="font-mono font-bold">!</span>
          {C.late(joinNames(late))}
        </p>
      ) : null}
    </header>
  );
}

/** Today's Play of the Day for this sport tab, in the play row's shape, or null. */
function usePotd(sport, picks) {
  const q = usePlayOfDay();
  const upcoming = useUpcomingAll();
  const play = q.data?.play;
  if (!play || (sport !== "all" && play.league !== sport)) return { play: null, pick: null, record: null };
  // The team colour for the badge: from the picks list, else from the game itself.
  const game = (upcoming.data?.games ?? []).find((g) => g.league === play.league && String(g.game_id) === String(play.game_id));
  const color = picks.find((p) => p.player_id === play.player_id)?.team_color
    ?? (play.is_home ? game?.home_brand : game?.away_brand)?.color;
  return { play, pick: potdAsPick(play, color), record: q.data?.record };
}

function TopPlays({ sport, now }) {
  const picks = useAllTopPicks();
  const all = useMemo(() => (picks.data?.picks ?? []).filter((p) => sport === "all" || p.league === sport), [picks.data, sport]);
  const potd = usePotd(sport, all);
  // Play of the Day has its own card, so the list leaves it out.
  const lead = potd.pick;
  const same = (p) => lead && p.player_id === lead.player_id && p.prop === lead.prop && p.game_id === lead.game_id;
  const rows = homePlays(all.filter((p) => !same(p)), PLAYS);
  const seeAll = `/picks${sport === "all" ? "" : `?sport=${sport}`}`;

  return (
    <div className="space-y-8">
      {lead ? <PlayOfTheDay pick={lead} play={potd.play} record={potd.record} now={now} /> : null}
      <section aria-labelledby="top-plays" className="min-w-0">
        <SectionHead id="top-plays" title={C.topPlays} note={rows.length ? C.marked(rows.length) : null}
                     to={all.length > rows.length ? seeAll : null} linkLabel={C.seeAll(all.length)} />
        {picks.isLoading ? <Rows n={PLAYS} tall /> : picks.isError ? <Note>{C.loadFailed}</Note> : !rows.length ? (
          <Note>{C.noPlays}</Note>
        ) : (
          <>
            <PlayHeads />
            <ol className="divide-y divide-line border-b border-line">
              {rows.map((p, i) => (
                <PlayRow key={`${p.league}-${p.game_id}-${p.player_id}-${p.prop}`} pick={p} rank={i + 1} marked index={i} now={now} />
              ))}
            </ol>
          </>
        )}
      </section>
    </div>
  );
}

function Form({ sport }) {
  const q = useTrends("all");
  const items = (q.data?.items ?? [])
    .filter((t) => (sport === "all" || t.league === sport) && (windowOf(t, 10).hot || windowOf(t, 10).cold))
    .slice(0, FORM_DESKTOP);
  if (!q.isLoading && !items.length) return null;
  return (
    <section aria-labelledby="form" className="min-w-0">
      <SectionHead id="form" title={C.form} note={C.formNote} />
      {q.isLoading ? <Rows n={FORM_PHONE} tall /> : (
        <ul className="divide-y divide-line border-b border-line">
          {items.map((t, i) => (
            <FormLine key={`${t.league}-${t.player_id}-${t.market}`} t={t} className={i >= FORM_PHONE ? "hidden lg:block" : undefined} />
          ))}
        </ul>
      )}
      <Link to="/hot-cold" className="mt-1 inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
        {C.allForm}
      </Link>
    </section>
  );
}

function Games({ sport, now }) {
  const q = useUpcomingAll();
  const { leagues } = useLeagues();
  const names = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  const when = (g) => startDate(g)?.getTime() ?? new Date(`${g.game_date}T23:00:00`).getTime();
  const games = (q.data?.games ?? []).filter((g) => sport === "all" || g.league === sport).sort((a, b) => when(a) - when(b));
  // All sports: a few from each league, soonest league first. One sport: its next games.
  const groups = [];
  for (const g of games) {
    let grp = groups.find((x) => x.id === g.league);
    if (!grp) groups.push((grp = { id: g.league, games: [] }));
    grp.games.push(g);
  }
  let budget = GAMES_ALL;
  const shown = sport === "all"
    ? groups.map((grp) => {
      const take = Math.min(grp.games.length, GAMES_PER_LEAGUE, budget);
      budget -= take;
      return { ...grp, rows: grp.games.slice(0, take) };
    }).filter((grp) => grp.rows.length)
    : [{ id: sport, games, rows: games.slice(0, GAMES_ALL) }];
  return (
    <section aria-labelledby="games" className="min-w-0">
      <SectionHead id="games" title={C.games} note={C.nextGames}
                   to="/games" linkLabel={C.seeAllPlain} />
      {q.isLoading ? <Rows n={6} /> : !games.length ? <Note>{C.noGames}</Note> : (
        <div className="space-y-3">
          {shown.map((grp) => (
            <div key={grp.id}>
              {sport === "all" ? (
                // No count: the feed holds at most 12 per league (hub/home.PER_LEAGUE), so it would undercount.
                <p className="type-agate pb-0.5 pt-2.5 font-semibold text-content">{names[grp.id] ?? grp.id.toUpperCase()}</p>
              ) : null}
              <ul className="divide-y divide-line border-y border-line">
                {grp.rows.map((g) => <li key={`${g.league}-${g.game_id}`}><GameRow game={g} league={g.league} now={now} /></li>)}
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function YourPicks() {
  const bets = useBets();
  const stats = useMemo(() => pickStats(bets.data), [bets.data]);
  const open = useMemo(() => (bets.data ?? []).filter((b) => b.status === "PENDING"), [bets.data]);
  const any = stats.won || stats.lost || stats.push || stats.pending;
  return (
    <section aria-labelledby="your-picks" className="min-w-0">
      <SectionHead id="your-picks" title={COPY.home.yourPicks} to="/my-picks" linkLabel={COPY.nav.myPicks} />
      {bets.isLoading ? <Rows n={3} /> : (
        <div className="space-y-2 pt-2">
          {any ? <RecordLine stats={stats} /> : <p className="type-body text-sm">{COPY.home.settledShowHere}</p>}
          {open.length ? (
            <ul className="divide-y divide-line border-y border-line">
              {open.slice(0, 3).map((b) => (
                <li key={b.id} className="flex min-h-12 items-center justify-between gap-3 py-2">
                  <span className="min-w-0">
                    <span className="type-row block truncate">{b.player_name || b.team_name}</span>
                    <span className="type-table block truncate">{marketLabel(b.prop_type)}</span>
                  </span>
                  <DirectionTag direction={b.direction} line={b.line} />
                </li>
              ))}
            </ul>
          ) : null}
          <ComparePanel stats={stats} />
        </div>
      )}
    </section>
  );
}

export default function HomePage({ setLeague }) {
  const now = useNow();
  const { isAuthenticated } = useAuth();
  const picks = useAllTopPicks();
  const upcoming = useUpcomingAll();
  const { leagues } = useLeagues();
  const [params, setParams] = useSearchParams();
  const sport = params.get("sport") || "all";
  const active = new Set([...(picks.data?.leagues ?? []), ...(upcoming.data?.leagues ?? [])]);
  const tabs = leagues.filter((l) => active.has(l.id));
  const choose = (id) => {
    if (id !== "all") setLeague?.(id);
    const next = new URLSearchParams(params);
    if (id === "all") next.delete("sport"); else next.set("sport", id);
    setParams(next, { replace: true });
  };

  return (
    <div>
      <Dateline computedAt={picks.data?.computed_at} now={now} />
      {tabs.length ? (
        <div className="mb-6 border-b border-line">
          <SportChips leagues={tabs} value={sport} onChange={choose} />
        </div>
      ) : null}
      <div className="grid gap-y-8 lg:grid-cols-[minmax(0,1fr)_21rem] lg:grid-rows-[auto_1fr] lg:gap-x-10">
        <div className="min-w-0 lg:col-start-1 lg:row-start-1"><TopPlays sport={sport} now={now} /></div>
        <div className="min-w-0 self-start lg:col-start-2 lg:row-start-1"><Form sport={sport} /></div>
        <div className="min-w-0 lg:col-start-1 lg:row-start-2"><Games sport={sport} now={now} /></div>
        {isAuthenticated ? <div className="min-w-0 self-start lg:col-start-2 lg:row-start-2"><YourPicks /></div> : null}
      </div>
    </div>
  );
}
