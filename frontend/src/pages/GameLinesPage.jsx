// src/pages/GameLinesPage.jsx
//
// One game in a game-lines-only league (CFB): both sides and their lines.
//
// No rosters - these leagues have team markets only, by decision (docs/
// EXPANSION-2026-09.md). Tapping a side opens the same team projection panel
// the NFL matchup screen uses, pointed at /leagues/{league}/... by the data
// hooks, so the fair line, stepper, "how we got here" and add-to-slip all come
// with it rather than being rebuilt.

import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, ArrowLeft, ChevronRight } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import TeamRecord from "../components/data/TeamRecord.jsx";
import PlayerProjectionPanel from "../components/matchup/PlayerProjectionPanel.jsx";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import { useAuth } from "../contexts/AuthContext.jsx";
import GameNav from "../components/matchup/GameNav.jsx";
import { useGameList } from "../hooks/useGameList.js";
import { useSwipe } from "../hooks/useSwipe.js";
import { useTrackNow } from "../hooks/useSubmitSlip.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { api } from "../services/api.js";
import { gameMeta } from "../utils/games.js";
import { useBackLink, useEnsureBackTarget } from "../utils/navigation.js";
import { formatSpread } from "../utils/games.js";
import { bookFromMargin, formatBookSpread } from "../utils/spread.js";

function side(matchup, isHome) {
  return {
    id: isHome ? matchup.home_team_id : matchup.away_team_id,
    name: isHome ? matchup.home_team_name : matchup.away_team_name,
    team_id: isHome ? matchup.home_team_id : matchup.away_team_id,
    team_abbr: isHome ? matchup.home_team_abbr : matchup.away_team_abbr,
    brand: isHome ? matchup.home_brand : matchup.away_brand,
    record: isHome ? matchup.home_record : matchup.away_record,
    is_home: isHome,
  };
}

function SideCard({ subject, tiles, onOpen, count }) {
  const spread = tiles?.SPREAD;
  return (
    <button type="button" onClick={onOpen}
            className="group flex w-full items-center gap-3 rounded-card border border-line bg-surface p-4 text-left transition-colors hover:border-line-strong hover:bg-elevated">
      <TeamBadge brand={subject.brand} abbr={subject.team_abbr} size="md" />
      <div className="min-w-0 flex-1">
        <p className="type-title truncate group-hover:text-accent-text">{subject.name}</p>
        <p className="tnum type-meta">
          {subject.is_home ? "Home" : "Away"}
          {subject.record ? <> · {subject.record}</> : null}
          {spread != null ? <> · {formatBookSpread(bookFromMargin(spread))}</> : null}
          {tiles?.TEAM_POINTS != null ? <> · {tiles.TEAM_POINTS} pts</> : null}
          {count ? <> · {count} in slip</> : null}
        </p>
      </div>
      <span className="inline-flex items-center gap-1 text-xs font-semibold text-accent-text">
        Lines <ChevronRight className="h-4 w-4" aria-hidden="true" />
      </span>
    </button>
  );
}

export default function GameLinesPage() {
  const { league, gameId } = useParams();
  // Back returns to wherever the user came from (Top Picks, Home, Players...);
  // opened directly, it falls back to Top Picks - in-app, never out of it.
  useEnsureBackTarget("/picks");
  const back = useBackLink("/picks");
  const meta = useLeagueMeta(league);
  const [searchParams, setSearchParams] = useSearchParams();
  const slip = useBetSlip();
  const [active, setActive] = useState(null);
  // Switching games keeps the route mounted, so close any open panel - it
  // belongs to the previous game. The slip itself persists.
  useEffect(() => { setActive(null); }, [gameId]);
  const nav = useGameList(league, gameId);
  const navigateTo = useNavigate();
  const pageRef = useRef(null);
  useSwipe(pageRef, {
    onLeft: () => nav.next && navigateTo(`/matchups/${league}/${nav.next.game_id}`),
    onRight: () => nav.prev && navigateTo(`/matchups/${league}/${nav.prev.game_id}`),
  });

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["gamelines-game", league, gameId],
    queryFn: () => api.get(`/leagues/${league}/games/${gameId}`),
    staleTime: 10 * 60 * 1000,
  });
  const matchup = data?.matchup;

  // Arriving from the slip or history with ?team=home|away.
  useEffect(() => {
    const wanted = searchParams.get("team");
    if (!matchup || (wanted !== "home" && wanted !== "away")) return;
    setActive(side(matchup, wanted === "home"));
    const next = new URLSearchParams(searchParams);
    ["team", "prop"].forEach((k) => next.delete(k));
    setSearchParams(next, { replace: true });
  }, [matchup, searchParams, setSearchParams]);

  const toSelection = ({ player, prop, projected, line, direction, opponentTeamId }) => ({
      league,
      sport: meta.sport,
      gameId,
      gameDate: matchup?.game_date ?? null,
      matchupLabel: matchup ? `${matchup.away_team_abbr ?? matchup.away_team_name} @ ${matchup.home_team_abbr ?? matchup.home_team_name}` : null,
      kind: "team",
      subjectId: player.id,
      subjectName: player.name,
      teamId: player.team_id,
      teamAbbr: player.team_abbr,
      teamBrand: player.brand,
      teamColor: player.brand?.color ?? null,
      headshotUrl: null,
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
    return <div className="space-y-4"><div className="skeleton h-28 rounded-card" /><div className="skeleton h-40 rounded-card" /></div>;
  }
  if (isError || !matchup) {
    return (
      <Card>
        <EmptyState icon={AlertCircle} tone="negative" title="Couldn't load this game" description={error?.message}
                    action={<Button variant="secondary" size="sm" onClick={() => refetch()}>Retry</Button>} />
      </Card>
    );
  }

  const count = (teamId) =>
    slip.list.filter((s) => s.league === league && String(s.gameId) === String(gameId)
                             && String(s.subjectId) === String(teamId)).length;
  const away = side(matchup, false);
  const home = side(matchup, true);

  return (
    <div ref={pageRef} className="space-y-4">
      <div className="flex items-center justify-between gap-2">
      <Link to={back.to} onClick={back.onClick} className="inline-flex items-center gap-1.5 rounded-md text-sm text-muted hover:text-content">
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        Back
      </Link>
        <GameNav league={league} gameId={gameId} />
      </div>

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
            <p className="type-overline">{meta.short_name}</p>
            <h1 className="font-display text-display-sm uppercase tracking-wide text-content sm:text-display-md">
              {matchup.away_team_name} @ {matchup.home_team_name}
            </h1>
            <p className="tnum type-meta mt-0.5">
              {gameMeta(matchup, { withDate: true })}
              {matchup.spread_line != null ? <> · {formatSpread(matchup)}</> : null}
            </p>
          </div>
        </div>
      </Card>

      <div className="grid gap-3 lg:grid-cols-2">
        <SideCard subject={away} tiles={data.away} onOpen={() => setActive(away)} count={count(away.id)} />
        <SideCard subject={home} tiles={data.home} onOpen={() => setActive(home)} count={count(home.id)} />
      </div>

      <PlayerProjectionPanel
        open={Boolean(active)}
        onClose={() => setActive(null)}
        subject={active}
        mode="team"
        matchup={matchup}
        league={league}
        gameId={gameId}
        propKeys={data.markets}
        selections={slip.selections}
        onAdd={handleAdd}
        onTrack={isAuthenticated ? handleTrack : undefined}
        onRemove={slip.remove}
      />
    </div>
  );
}
