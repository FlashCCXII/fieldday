// src/pages/MatchupPage.jsx
//
// Step two of the matchup-first flow: both rosters, scoped to the game the user
// picked. Several players and several markets each can be ticked off in one
// pass and submitted as a single slip.
//
// What this replaces: a search box per prop. Previously every prop meant
// re-entering the player name, the opponent, and home/away - so four props on
// the same game meant doing the same three lookups four times. Here the
// matchup supplies opponent and location, and they never get typed at all.

import React, { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertCircle, ArrowLeft, Users } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import BetSlip from "../components/matchup/BetSlip.jsx";
import PlayerPropPicker from "../components/matchup/PlayerPropPicker.jsx";
import { useMatchupRoster } from "../hooks/useSchedule.js";
import { useTrackBets } from "../hooks/useBets.js";
import { useAuth } from "../contexts/AuthContext.jsx";

/** Round a projection to the nearest half, which is how lines are actually posted. */
function toHalfPoint(value) {
  if (value == null || Number.isNaN(Number(value))) return "";
  return String(Math.round(Number(value) * 2) / 2);
}

function RosterColumn({
  title,
  subtitle,
  players,
  league,
  propKeys,
  opponentTeamId,
  isHome,
  selectionsByPlayer,
  onToggleProp,
}) {
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-content">{title}</h2>
        <p className="text-xs text-subtle">{subtitle}</p>
      </div>
      {players.length ? (
        <ul className="max-h-[28rem] overflow-y-auto">
          {players.map((player) => (
            <PlayerPropPicker
              key={player.id}
              player={player}
              league={league}
              props={propKeys}
              opponentTeamId={opponentTeamId}
              isHome={isHome}
              selectedProps={selectionsByPlayer.get(String(player.id)) ?? new Set()}
              onToggleProp={onToggleProp}
            />
          ))}
        </ul>
      ) : (
        <CardBody>
          <p className="text-sm text-muted">
            No roster found for this team. The player data may not cover this
            season yet.
          </p>
        </CardBody>
      )}
    </Card>
  );
}

export default function MatchupPage() {
  const { league, gameId } = useParams();
  const { isAuthenticated } = useAuth();
  const { data, isLoading, isError, error, refetch } = useMatchupRoster(league, gameId);
  const trackBets = useTrackBets();

  // Keyed by `${playerId}::${prop}` so the same player can carry several
  // markets and the same market can appear for several players.
  const [selections, setSelections] = useState({});
  const [submitError, setSubmitError] = useState(null);
  const [confirmation, setConfirmation] = useState(null);

  const matchup = data?.matchup;

  const selectionsByPlayer = useMemo(() => {
    const map = new Map();
    for (const s of Object.values(selections)) {
      const key = String(s.subjectId);
      if (!map.has(key)) map.set(key, new Set());
      map.get(key).add(s.prop);
    }
    return map;
  }, [selections]);

  const handleToggleProp = (player, prop, projected) => {
    const key = `${player.id}::${prop}`;
    setSubmitError(null);
    setSelections((current) => {
      if (current[key]) {
        const { [key]: _removed, ...rest } = current;
        return rest;
      }
      // The player's own team is the subject; the other side is the opponent.
      const opponentTeamId = player.is_home
        ? matchup.away_team_id
        : matchup.home_team_id;
      return {
        ...current,
        [key]: {
          key,
          subjectId: player.id,
          subjectName: player.name,
          teamId: player.team_id,
          opponentTeamId,
          isHome: player.is_home,
          prop,
          projected,
          // Pre-filling from the projection makes the common case one click:
          // the user is usually adjusting a posted line by half a point, not
          // typing a number from scratch.
          line: toHalfPoint(projected),
          direction: "OVER",
        },
      };
    });
  };

  const handleChange = (key, patch) =>
    setSelections((current) => ({ ...current, [key]: { ...current[key], ...patch } }));

  const handleRemove = (key) =>
    setSelections((current) => {
      const { [key]: _removed, ...rest } = current;
      return rest;
    });

  const handleSubmit = async () => {
    setSubmitError(null);
    const payload = Object.values(selections).map((s) => ({
      sport: league === "nba" ? "BASKETBALL" : "FOOTBALL",
      prop_type: s.prop,
      line: Number(s.line),
      direction: s.direction,
      is_home: s.isHome,
      opponent_team_id: s.opponentTeamId,
      ...(league === "nba"
        ? { basketball_player_id: Number(s.subjectId), basketball_game_id: Number(gameId) }
        : { nfl_player_id: String(s.subjectId), nfl_game_id: Number(gameId) }),
    }));

    try {
      const created = await trackBets.mutateAsync(payload);
      setSelections({});
      setConfirmation(`Tracked ${created.length} ${created.length === 1 ? "bet" : "bets"}.`);
    } catch (err) {
      setSubmitError(err.message || "Could not track these bets.");
    }
  };

  if (isLoading) {
    return (
      <div className="space-y-3">
        <div className="skeleton h-20 rounded-xl" />
        <div className="grid gap-3 lg:grid-cols-2">
          <div className="skeleton h-96 rounded-xl" />
          <div className="skeleton h-96 rounded-xl" />
        </div>
      </div>
    );
  }

  if (isError || !matchup) {
    return (
      <Card>
        <EmptyState
          icon={AlertCircle}
          tone="negative"
          title="Couldn't load this matchup"
          description={error?.message}
          action={
            <Button variant="secondary" size="sm" onClick={() => refetch()}>
              Retry
            </Button>
          }
        />
      </Card>
    );
  }

  const selectionList = Object.values(selections);

  return (
    <div className="space-y-4">
      <Link
        to="/matchups"
        className="inline-flex items-center gap-1.5 rounded-md text-sm text-muted hover:text-content"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        All matchups
      </Link>

      <Card>
        <CardBody className="py-4">
          <p className="text-xs text-subtle">
            {matchup.game_date}
            {matchup.week ? ` · Week ${matchup.week}` : ""}
          </p>
          <h1 className="mt-1 text-base font-semibold text-content">
            {matchup.away_team_name} at {matchup.home_team_name}
          </h1>
          <p className="mt-1 text-xs text-subtle">
            Home and away come from the schedule — every projection below is
            already set for the right side.
          </p>
        </CardBody>
      </Card>

      {confirmation ? (
        <Card>
          <CardBody className="flex items-center justify-between gap-3 py-3">
            <p role="status" className="text-sm text-positive">
              {confirmation}
            </p>
            <Link to="/history" className="text-sm font-medium text-accent-text hover:underline">
              View history
            </Link>
          </CardBody>
        </Card>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-2">
        <RosterColumn
          title={matchup.away_team_name || matchup.away_team_abbr}
          subtitle="Away"
          players={data.away_players}
          league={league}
          propKeys={data.player_props}
          opponentTeamId={matchup.home_team_id}
          isHome={false}
          selectionsByPlayer={selectionsByPlayer}
          onToggleProp={handleToggleProp}
        />
        <RosterColumn
          title={matchup.home_team_name || matchup.home_team_abbr}
          subtitle="Home"
          players={data.home_players}
          league={league}
          propKeys={data.player_props}
          opponentTeamId={matchup.away_team_id}
          isHome
          selectionsByPlayer={selectionsByPlayer}
          onToggleProp={handleToggleProp}
        />
      </div>

      {!selectionList.length ? (
        <Card>
          <EmptyState
            icon={Users}
            title="Nothing selected yet"
            description="Expand a player to see their projections, then tick the markets you want. Pick as many as you like across both teams — they're tracked together."
          />
        </Card>
      ) : null}

      <BetSlip
        selections={selectionList}
        onChange={handleChange}
        onRemove={handleRemove}
        onClear={() => setSelections({})}
        onSubmit={handleSubmit}
        submitting={trackBets.isPending}
        isLoggedIn={isAuthenticated}
        error={submitError}
      />
    </div>
  );
}
