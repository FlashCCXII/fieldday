// src/pages/MatchupPage.jsx
//
// One game: both rosters, and the projection overlay for whoever you tap.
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
import { AlertCircle, ArrowLeft } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import PlayerRow from "../components/matchup/PlayerRow.jsx";
import PlayerProjectionPanel from "../components/matchup/PlayerProjectionPanel.jsx";
import TeamRecord from "../components/data/TeamRecord.jsx";
import { recordOf } from "../utils/games.js";
import GamePicks from "../components/matchup/GamePicks.jsx";
import { useTrackNow } from "../hooks/useSubmitSlip.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import GameNav from "../components/matchup/GameNav.jsx";
import { useGameList } from "../hooks/useGameList.js";
import { useSwipe } from "../hooks/useSwipe.js";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import { useMatchupRoster } from "../hooks/useSchedule.js";
import { gameMeta } from "../utils/games.js";
import { cn } from "../utils/cn.js";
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

function RosterColumn({ side, matchup, players, filter, showAll, selectionsByPlayer, onOpenPlayer, onOpenTeam, teamCount, className }) {
  const isHome = side === "home";
  const brand = isHome ? matchup.home_brand : matchup.away_brand;
  const name = isHome ? matchup.home_team_name : matchup.away_team_name;
  const abbr = isHome ? matchup.home_team_abbr : matchup.away_team_abbr;

  // `is_primary` is decided server-side because the rule differs by sport.
  const visible = players.filter(
    (p) => (showAll || p.is_primary) && (!filter || (p.position_group || p.position) === filter)
  );

  return (
    <Card className={cn("overflow-hidden", className)}>
      <div className="flex items-center gap-3 border-b border-line px-4 py-3">
        <TeamBadge brand={brand} abbr={abbr} size="md" />
        <div className="min-w-0 flex-1">
          <h2 className="type-title truncate">{name || abbr}</h2>
          <p className="type-meta">
            {isHome ? "Home" : "Away"}
            {recordOf(matchup, side) ? ` · ${recordOf(matchup, side)}` : ""} · {visible.length} shown
          </p>
        </div>
        {/* Team markets live here rather than on a separate screen. */}
        <button
          type="button"
          onClick={onOpenTeam}
          className="shrink-0 rounded-lg border border-line px-2.5 py-1.5 text-xs font-semibold text-muted transition-colors hover:border-line-strong hover:bg-elevated hover:text-content"
        >
          Team props{teamCount ? <span className="ml-1 text-accent-text">({teamCount})</span> : null}
        </button>
      </div>
      {visible.length ? (
        <ul className="divide-y divide-line">
          {visible.map((player) => (
            <PlayerRow key={player.id} player={player}
                       selectedCount={(selectionsByPlayer.get(String(player.id)) ?? new Set()).size}
                       onOpen={onOpenPlayer} />
          ))}
        </ul>
      ) : (
        <p className="type-body px-4 py-6">
          {players.length ? "No one here with this filter. Try All." : "No roster found for this team yet."}
        </p>
      )}
    </Card>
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
  const { selectionsByPlayer, teamCounts } = useMemo(() => {
    const byPlayer = new Map();
    const byTeam = new Map();
    for (const s of slip.list) {
      if (s.league !== league || String(s.gameId) !== String(gameId)) continue;
      const key = String(s.subjectId);
      if (s.kind === "team") byTeam.set(key, (byTeam.get(key) || 0) + 1);
      else {
        if (!byPlayer.has(key)) byPlayer.set(key, new Set());
        byPlayer.get(key).add(s.prop);
      }
    }
    return { selectionsByPlayer: byPlayer, teamCounts: byTeam };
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
      <div className="space-y-4">
        <div className="skeleton h-28 rounded-card" />
        <div className="grid gap-4 lg:grid-cols-2"><div className="skeleton h-96 rounded-card" /><div className="skeleton h-96 rounded-card" /></div>
      </div>
    );
  }

  if (isError || !matchup) {
    return (
      <Card>
        <EmptyState icon={AlertCircle} tone="negative" title="Couldn't load this matchup" description={error?.message}
                    action={<Button variant="secondary" size="sm" onClick={() => refetch()}>Retry</Button>} />
      </Card>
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
      onOpenTeam={() => setActiveSubject({ mode: "team", subject: teamSubject(matchup, s === "home") })}
      teamCount={teamCounts.get(String(s === "home" ? matchup.home_team_id : matchup.away_team_id))}
      className={s === side ? "" : "hidden lg:block"}
    />
  );

  const positions = league === "nfl" ? POSITION_FILTERS : [];

  return (
    <div ref={pageRef} className="space-y-4">
      <div className="flex items-center justify-between gap-2">
      <Link to={back.to} onClick={back.onClick} className="inline-flex items-center gap-1.5 rounded-md text-sm text-muted hover:text-content">
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        Back
      </Link>
        <GameNav league={league} gameId={gameId} />
      </div>

      {/* Header: the matchup at a glance */}
      <Card className="p-4 sm:p-5">
        <div className="flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <span className="flex flex-col items-center gap-0.5">
              <TeamBadge brand={matchup.away_brand} abbr={matchup.away_team_abbr} size="lg" />
              <TeamRecord record={matchup.away_record} />
            </span>
            <span className="font-display text-display-sm text-subtle">@</span>
            <span className="flex flex-col items-center gap-0.5">
              <TeamBadge brand={matchup.home_brand} abbr={matchup.home_team_abbr} size="lg" />
              <TeamRecord record={matchup.home_record} />
            </span>
          </div>
          <div className="min-w-0 text-right">
            <h1 className="font-display text-display-sm uppercase tracking-wide text-content sm:text-display-md">
              {matchup.away_team_abbr} @ {matchup.home_team_abbr}
            </h1>
            <p className="tnum type-meta mt-0.5">{gameMeta(matchup, { withDate: true })}</p>
          </div>
        </div>
      </Card>

      <GamePicks league={league} gameId={gameId} />

      {/* Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="radiogroup" aria-label="Team" className="flex gap-0.5 rounded-lg border border-line bg-surface p-0.5 lg:hidden">
          {["away", "home"].map((s) => {
            const abbr = s === "home" ? matchup.home_team_abbr : matchup.away_team_abbr;
            const brand = s === "home" ? matchup.home_brand : matchup.away_brand;
            return (
              <button key={s} type="button" role="radio" aria-checked={side === s} onClick={() => setSide(s)}
                      className={cn("inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-semibold",
                                    side === s ? "bg-elevated text-content" : "text-subtle hover:text-content")}>
                <TeamBadge brand={brand} abbr={abbr} size="xs" />
                {abbr}
              </button>
            );
          })}
        </div>
        {positions.length ? (
          <div className="-mx-1 flex gap-1 overflow-x-auto px-1" role="group" aria-label="Filter by position">
            {[null, ...positions].map((p) => (
              <button key={p || "all"} type="button" aria-pressed={filter === p} onClick={() => setFilter(p)}
                      className={cn("shrink-0 rounded-full border px-3 py-1 text-xs font-semibold transition-colors",
                                    filter === p ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:border-line-strong hover:text-content")}>
                {p || "All positions"}
              </button>
            ))}
          </div>
        ) : null}
        <button type="button" role="switch" aria-checked={showAll} onClick={() => setShowAll((v) => !v)}
                className={cn("shrink-0 rounded-full border px-3 py-1 text-xs font-semibold transition-colors",
                              showAll ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:border-line-strong hover:text-content")}>
          {showAll ? "Full roster" : "Starters & rotation"}
        </button>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {column("away")}
        {column("home")}
      </div>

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
