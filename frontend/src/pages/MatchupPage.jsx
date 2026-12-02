// src/pages/MatchupPage.jsx
//
// One game (DESIGN.md, "Pages"): the score line, this game's top plays first,
// the team props out on the page, then both rosters, and the projection view
// for whoever you tap.
//
//   phone     a team switcher (away | home) shows one roster at a time, so the
//             home side isn't a long scroll below the away side
//   desktop   both rosters side by side
//
// Position chips filter the roster; "All" reveals the deep bench the default
// view hides. The bet slip is NOT here any more - it lives in the app shell
// (components/layout/AppShell.jsx) so it's visible from every screen.

import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

import Button from "../components/ui/Button.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import PlayerRow from "../components/matchup/PlayerRow.jsx";
import PlayerProjectionPanel from "../components/matchup/PlayerProjectionPanel.jsx";
import { recordOf, formatSpread, gameStatus } from "../utils/games.js";
import { sheetTime } from "../utils/sheet.js";
import GamePicks from "../components/matchup/GamePicks.jsx";
import TeamProps from "../components/sheet/TeamProps.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import { chipClass } from "../components/filters/chip.js";
import { COPY } from "../copy/index.js";
import { useTrackNow } from "../hooks/useSubmitSlip.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import GameNav from "../components/matchup/GameNav.jsx";
import { useGameList } from "../hooks/useGameList.js";
import { useSwipe } from "../hooks/useSwipe.js";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import { useMatchupRoster } from "../hooks/useSchedule.js";
import { cn } from "../utils/cn.js";

const G = COPY.game;
import { useBackLink, useEnsureBackTarget } from "../utils/navigation.js";

const POSITION_FILTERS = ["QB", "RB", "WR", "TE", "K"];

function teamSubject(matchup, isHome) {
  if (!matchup) return null;
  return {
    id: isHome ? matchup.home_team_id : matchup.away_team_id,
    name: isHome ? matchup.home_team_name : matchup.away_team_name,
    team_id: isHome ? matchup.home_team_id : matchup.away_team_id,
    team_abbr: isHome ? matchup.home_team_abbr : matchup.away_team_abbr,
    brand: isHome ? matchup.home_brand : matchup.away_brand,
    is_home: isHome,
  };
}

function RosterColumn({ side, matchup, players, filter, showAll, selectionsByPlayer, onOpenPlayer, className }) {
  const isHome = side === "home";
  const brand = isHome ? matchup.home_brand : matchup.away_brand;
  const name = isHome ? matchup.home_team_name : matchup.away_team_name;
  const abbr = isHome ? matchup.home_team_abbr : matchup.away_team_abbr;

  // `is_primary` is decided server-side because the rule differs by sport.
  const visible = players.filter(
    (p) => (showAll || p.is_primary) && (!filter || (p.position_group || p.position) === filter)
  );

  return (
    <div className={cn("min-w-0", className)}>
      <div className="flex items-center gap-2 border-b border-line-strong pb-2 pt-1">
        <TeamBadge brand={brand} abbr={abbr} size="sm" />
        <h3 className="type-row min-w-0 flex-1 truncate">{name || abbr}</h3>
        <span className="type-agate shrink-0">
          {[isHome ? G.home : G.away, recordOf(matchup, side), G.shown(visible.length)].filter(Boolean).join(", ")}
        </span>
      </div>
      {visible.length ? (
        <ul className="divide-y divide-line border-b border-line">
          {visible.map((player) => (
            <PlayerRow key={player.id} player={player}
                       selectedCount={(selectionsByPlayer.get(String(player.id)) ?? new Set()).size}
                       onOpen={onOpenPlayer} />
          ))}
        </ul>
      ) : (
        <p className="type-body py-4 text-sm">{players.length ? G.noneFiltered : G.noRoster}</p>
      )}
    </div>
  );
}

/** The score line: both teams as a sportsbook prints them, then the time, the posted spread and the total. */
function ScoreLine({ matchup: m }) {
  const final = m.is_final;
  const status = gameStatus(m);
  const side = (s) => {
    const home = s === "home";
    const score = home ? m.home_score : m.away_score;
    const won = final && (home ? m.home_score > m.away_score : m.away_score > m.home_score);
    return (
      <div className="flex min-h-11 items-center gap-3">
        <TeamBadge brand={home ? m.home_brand : m.away_brand} abbr={home ? m.home_team_abbr : m.away_team_abbr} size="md" />
        <span className={cn("type-section min-w-0 flex-1 truncate", final && !won && "text-muted")}>
          {home ? <span className="mr-1.5 font-normal text-subtle">@</span> : null}
          {(home ? m.home_team_name : m.away_team_name) || (home ? m.home_team_abbr : m.away_team_abbr)}
        </span>
        <span className="type-agate shrink-0">{recordOf(m, s) ?? ""}</span>
        {final ? <span className={cn("type-stat w-14 shrink-0 text-right", !won && "text-muted")}>{score}</span> : null}
      </div>
    );
  };
  const when = final ? COPY.sheet.final : status === "live" ? COPY.sheet.live : status === "pending" ? COPY.sheet.pending : sheetTime(m);
  return (
    <header className="border-b-[1.5px] border-line-strong pb-3">
      <h1 className="sr-only">{m.away_team_name} at {m.home_team_name}</h1>
      <div className="space-y-1">{side("away")}{side("home")}</div>
      <p className="type-agate mt-2 flex flex-wrap gap-x-5">
        <span className={cn(status === "live" && !final && "font-semibold text-accent-text")}>{when}</span>
        {!final && formatSpread(m) ? <span>{formatSpread(m)}</span> : null}
        {!final && m.total_line != null ? <span>{G.total} {Number(m.total_line)}</span> : null}
      </p>
    </header>
  );
}

export default function MatchupPage() {
  const { league, gameId } = useParams();
  // Back returns to wherever the user came from (Top Picks, Home, Players...);
  // opened directly, it falls back to Top Picks - in-app, never out of it.
  useEnsureBackTarget("/picks");
  const back = useBackLink("/picks");
  const [searchParams, setSearchParams] = useSearchParams();
  const { data, isLoading, isError, error, refetch } = useMatchupRoster(league, gameId);
  const slip = useBetSlip();

  const [filter, setFilter] = useState(null);
  const [showAll, setShowAll] = useState(false);
  const [side, setSide] = useState("away");
  const [activeSubject, setActiveSubject] = useState(null);
  // Switching games keeps the route mounted, so close any open panel - it
  // belongs to the previous game. The slip itself persists.
  useEffect(() => { setActiveSubject(null); }, [gameId]);
  const nav = useGameList(league, gameId);
  const navigateTo = useNavigate();
  const pageRef = useRef(null);
  useSwipe(pageRef, {
    onLeft: () => nav.next && navigateTo(`/matchups/${league}/${nav.next.game_id}`),
    onRight: () => nav.prev && navigateTo(`/matchups/${league}/${nav.prev.game_id}`),
  });

  const matchup = data?.matchup;

  // Arriving from a pick, the slip or history: ?player=<id> or ?team=home|away
  // says which projection to open. Cleared once used, so Back doesn't reopen it.
  useEffect(() => {
    const wanted = searchParams.get("player");
    const wantedTeam = searchParams.get("team");
    if ((!wanted && !wantedTeam) || !data) return;
    if (wantedTeam === "home" || wantedTeam === "away") {
      setActiveSubject({ mode: "team", subject: teamSubject(data.matchup, wantedTeam === "home") });
    } else {
      const player = [...data.home_players, ...data.away_players].find((p) => String(p.id) === String(wanted));
      if (player) {
        setActiveSubject({ mode: "player", subject: player });
        setSide(player.is_home ? "home" : "away");
      }
    }
    const next = new URLSearchParams(searchParams);
    ["player", "team", "prop"].forEach((k) => next.delete(k));
    setSearchParams(next, { replace: true });
  }, [data, searchParams, setSearchParams]);

  // Only THIS matchup's picks light up the roster.
  const selectionsByPlayer = useMemo(() => {
    const byPlayer = new Map();
    for (const s of slip.list) {
      if (s.league !== league || String(s.gameId) !== String(gameId) || s.kind === "team") continue;
      const key = String(s.subjectId);
      if (!byPlayer.has(key)) byPlayer.set(key, new Set());
      byPlayer.get(key).add(s.prop);
    }
    return byPlayer;
  }, [slip.list, league, gameId]);

  const toSelection = ({ player, mode = "player", prop, projected, line, direction, opponentTeamId }) => ({
      // Everything needed to submit, price, DRAW and navigate back to this
      // pick without the route it came from - the slip outlives this page.
      league,
      gameId,
      gameDate: matchup?.game_date ?? null,
      matchupLabel: matchup ? `${matchup.away_team_abbr} @ ${matchup.home_team_abbr}` : null,
      kind: mode,
      subjectId: player.id,
      subjectName: player.name,
      teamId: player.team_id,
      teamAbbr: player.team_abbr,
      teamBrand: mode === "team" ? player.brand : null,
      teamColor: player.team_color ?? player.brand?.color ?? null,
      headshotUrl: player.headshot_url ?? null,
      opponentTeamId,
      isHome: player.is_home,
      prop,
      projected,
      line,
      direction,
  });
  const handleAdd = (args) => slip.add(toSelection(args));
  const trackNow = useTrackNow();
  const { isAuthenticated } = useAuth();
  const handleTrack = (args) => trackNow.run(toSelection(args));

  if (isLoading) {
    return (
      <div className="space-y-6" aria-hidden="true">
        <div className="skeleton h-28" />
        <div className="grid gap-6 lg:grid-cols-2"><div className="skeleton h-96" /><div className="skeleton h-96" /></div>
      </div>
    );
  }

  if (isError || !matchup) {
    return (
      <div className="space-y-3 border-t-[1.5px] border-line-strong py-4">
        <p className="type-body">{G.loadFailed}</p>
        <Button variant="secondary" size="sm" onClick={() => refetch()}>{COPY.gamesPage.tryAgain}</Button>
        {error?.message ? <p className="type-agate">{error.message}</p> : null}
      </div>
    );
  }

  const column = (s) => (
    <RosterColumn
      side={s}
      matchup={matchup}
      players={s === "home" ? data.home_players : data.away_players}
      filter={filter}
      showAll={showAll}
      selectionsByPlayer={selectionsByPlayer}
      onOpenPlayer={(p) => setActiveSubject({ mode: "player", subject: p })}
      className={s === side ? "" : "hidden lg:block"}
    />
  );

  const positions = league === "nfl" ? POSITION_FILTERS : [];

  return (
    <div ref={pageRef} className="space-y-8">
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-2">
          <Link to={back.to} onClick={back.onClick}
                className="inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-accent-text hover:underline">
            <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            {G.back}
          </Link>
          <GameNav league={league} gameId={gameId} />
        </div>
        <ScoreLine matchup={matchup} />
      </div>

      {/* Side by side on desktop, so the marked rows don't run the full width. */}
      <div className="grid items-start gap-x-10 gap-y-8 lg:grid-cols-2">
        <GamePicks league={league} gameId={gameId} />
        {data.team_props?.length ? (
          <TeamProps league={league} gameId={gameId} matchup={matchup}
                     onOpenTeam={(isHome) => setActiveSubject({ mode: "team", subject: teamSubject(matchup, isHome) })} />
        ) : null}
      </div>

      <section aria-labelledby="players" className="min-w-0 space-y-3">
        <SectionHead id="players" title={G.players} />
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <div role="radiogroup" aria-label="Team" className="flex gap-4 lg:hidden">
            {["away", "home"].map((s) => {
              const abbr = s === "home" ? matchup.home_team_abbr : matchup.away_team_abbr;
              const brand = s === "home" ? matchup.home_brand : matchup.away_brand;
              return (
                <button key={s} type="button" role="radio" aria-checked={side === s} onClick={() => setSide(s)}
                        className={chipClass(side === s)}>
                  <TeamBadge brand={brand} abbr={abbr} size="xs" />
                  {s === "home" ? matchup.home_team_name ?? abbr : matchup.away_team_name ?? abbr}
                </button>
              );
            })}
          </div>
          {positions.length ? (
            <div className="-mx-1 flex gap-3 overflow-x-auto px-1" role="group" aria-label="Filter by position">
              {[null, ...positions].map((p) => (
                <button key={p || "all"} type="button" aria-pressed={filter === p} onClick={() => setFilter(p)}
                        className={chipClass(filter === p)}>
                  {p || G.allPositions}
                </button>
              ))}
            </div>
          ) : null}
          <button type="button" role="switch" aria-checked={showAll} onClick={() => setShowAll((v) => !v)}
                  className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
            {showAll ? G.starters : G.fullRoster}
          </button>
        </div>
        <div className="grid gap-x-10 gap-y-6 lg:grid-cols-2">
          {column("away")}
          {column("home")}
        </div>
      </section>

      <PlayerProjectionPanel
        open={Boolean(activeSubject?.subject)}
        onClose={() => setActiveSubject(null)}
        subject={activeSubject?.subject ?? null}
        mode={activeSubject?.mode ?? "player"}
        matchup={matchup}
        league={league}
        gameId={gameId}
        propKeys={activeSubject?.mode === "team" ? data.team_props : data.player_props}
        selections={slip.selections}
        onAdd={handleAdd}
        onTrack={isAuthenticated ? handleTrack : undefined}
        onRemove={slip.remove}
      />
    </div>
  );
}
