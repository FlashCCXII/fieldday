// src/pages/ProjectionPage.jsx
//
// Single-subject deep dive. Selection is matchup-first, matching the Matchups
// tab: choose a fixture, then choose a player (or a side) from it, and the
// opponent and home/away follow from the schedule instead of being typed.
//
// The manual path is still here as an escape hatch. It's the only way to reach
// a player whose team is on a bye, a fixture outside the schedule window, or a
// hypothetical "what would X do against Y" — none of which the matchup path
// can express.

import React, { useEffect, useMemo, useState } from "react";
import { AlertCircle, Home, Plane } from "lucide-react";

import Combobox from "../components/ui/Combobox.jsx";
import Button from "../components/ui/Button.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import Card, { CardBody } from "../components/ui/Card.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import ProjectionResultDisplay from "../components/ProjectionResultDisplay.jsx";
import MatchupSubjectPicker from "../components/matchup/MatchupSubjectPicker.jsx";
import { cn } from "../utils/cn.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useRosters, useProjectionSummary, usePricedLine } from "../hooks/useProjections.js";
import { useLeagueMeta } from "../hooks/useLeagues.js";
import { Link } from "react-router-dom";
import { priceLine, toHalfPoint } from "../utils/lines.js";
import { bookFromMargin, isSpread, toApiLine } from "../utils/spread.js";
import { useTrackBet } from "../hooks/useBets.js";

const DEBOUNCE_MS = 400;

/**
 * Rosters and free-form projections exist only for NFL/NBA. Without this the
 * roster hooks below fall through to the NFL endpoints for any other league -
 * CFB would have listed NFL teams.
 */
export default function ProjectionPage({ league }) {
  const meta = useLeagueMeta(league);
  if (meta.isGameLines) {
    return (
      <div className="space-y-4">
        <PageHeader title="Find a projection" />
        <Card>
          <EmptyState title={`${meta.name ?? meta.short_name} has game lines only`}
                      description="Open a game from the Games tab for its spread, total and moneyline."
                      action={<Link to="/games" className="text-sm font-medium text-accent-text hover:underline">Go to Games</Link>} />
        </Card>
      </div>
    );
  }
  return <ProjectionFinder league={league} />;
}

function ProjectionFinder({ league }) {
  const { isAuthenticated } = useAuth();

  const [mode, setMode] = useState("player");
  // "matchup" derives opponent and location from a real fixture; "manual" is
  // the free-text fallback.
  const [source, setSource] = useState("matchup");

  const [matchup, setMatchup] = useState(null);
  const [subject, setSubject] = useState(null);
  const [manualOpponent, setManualOpponent] = useState(null);
  const [manualIsHome, setManualIsHome] = useState(true);

  const [selectedProp, setSelectedProp] = useState(null);
  const [line, setLine] = useState("");
  const [debouncedLine, setDebouncedLine] = useState("");
  const [betDirection, setBetDirection] = useState("OVER");
  const [awaitingFairLine, setAwaitingFairLine] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState(null);
  const [toast, setToast] = useState(null);

  const { teams, players } = useRosters(league);
  const trackBet = useTrackBet();

  const fromMatchup = source === "matchup";

  // Opponent and location are DERIVED in matchup mode. Keeping one pair of
  // values for both paths means everything downstream — the queries, the
  // display, the track-bet payload — stays identical regardless of how the
  // selection was made.
  const opponent = useMemo(() => {
    if (!fromMatchup) return manualOpponent;
    if (!matchup || !subject) return null;
    return subject.is_home
      ? { id: matchup.away_team_id, name: matchup.away_team_name }
      : { id: matchup.home_team_id, name: matchup.home_team_name };
  }, [fromMatchup, manualOpponent, matchup, subject]);

  const isHome = fromMatchup ? Boolean(subject?.is_home) : manualIsHome;

  const subjectOptions = mode === "player" ? players.data ?? [] : teams.data ?? [];
  const opponentOptions = useMemo(
    () => (teams.data ?? []).filter((t) => !(mode === "team" && subject && t.id === subject.id)),
    [teams.data, mode, subject]
  );

  const resetSelection = () => {
    setMatchup(null);
    setSubject(null);
    setManualOpponent(null);
    setSelectedProp(null);
    setLine("");
    setDebouncedLine("");
    setSubmitted(false);
    setFormError(null);
  };

  // Clear everything when the league changes - the previous selections refer
  // to entities that no longer exist in the new league.
  useEffect(() => {
    resetSelection();
    setMode("player");
  }, [league]);

  // Debounce the line so typing doesn't fire a request per keystroke.
  useEffect(() => {
    const id = setTimeout(() => setDebouncedLine(line), DEBOUNCE_MS);
    return () => clearTimeout(id);
  }, [line]);

  const summary = useProjectionSummary({
    league,
    mode,
    subject,
    opponent,
    isHome,
    enabled: submitted,
  });

  const detail = usePricedLine({
    league,
    mode,
    subject,
    opponent,
    isHome,
    propType: selectedProp,
    line: priceLine(line, debouncedLine),
    direction: betDirection,
  });

  // Fill the line with the fair line once it arrives (see FairLine.jsx for
  // why not the average). Team markets have no ladder: fall back to the
  // average on a half-point.
  useEffect(() => {
    if (!awaitingFairLine || !detail.fresh) return;
    setAwaitingFairLine(false);
    if (detail.fairLine != null) setLine(String(detail.fairLine));
    else setLine((cur) => cur || toHalfPoint(isSpread(selectedProp)
      ? bookFromMargin(detail.data?.projected_stat) : detail.data?.projected_stat));
  }, [awaitingFairLine, detail.fresh, detail.fairLine, detail.data]);

  const handleModeChange = (nextMode) => {
    setMode(nextMode);
    resetSelection();
  };

  const handleSourceChange = (nextSource) => {
    setSource(nextSource);
    resetSelection();
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    if (!subject || !opponent) {
      setFormError(
        fromMatchup
          ? `Pick a matchup and a ${mode} to continue.`
          : `Select a ${mode} and an opponent to continue.`
      );
      return;
    }
    setFormError(null);
    setSelectedProp(null);
    setLine("");
    setDebouncedLine("");
    setSubmitted(true);
  };

  const handlePropSelect = (propKey) => {
    if (propKey === selectedProp) {
      setSelectedProp(null);
      return;
    }
    setSelectedProp(propKey);
    // Anytime TD's line is always 0.5; everything else waits for its fair line.
    if (propKey === "ANYTIME_TD") {
      setLine("0.5");
      setAwaitingFairLine(false);
    } else {
      setLine("");
      setAwaitingFairLine(true);
    }
  };

  const handleTrackBet = async () => {
    if (!selectedProp || !line) return;

    // A bet built from a matchup carries the game id. One built manually
    // doesn't, and the server matches it to the next meeting of the two sides
    // (backend/core/bet_linking.py) so it can still settle itself.
    const gameLink =
      fromMatchup && matchup
        ? league === "nba"
          ? { basketball_game_id: matchup.game_id }
          : { nfl_game_id: matchup.game_id }
        : {};

    const payload = {
      sport: league === "nba" ? "BASKETBALL" : "FOOTBALL",
      prop_type: selectedProp,
      // Spreads are typed book style; the API wants a margin (utils/spread.js).
      line: parseFloat(toApiLine(selectedProp, line)),
      direction: betDirection,
      opponent_team_id: opponent.id,
      is_home: isHome,
      ...gameLink,
      ...(mode === "player"
        ? league === "nba"
          ? { basketball_player_id: Number(subject.id) }
          : { nfl_player_id: String(subject.id) }
        : league === "nba"
          ? { basketball_team_id: Number(subject.id) }
          : { nfl_team_id: Number(subject.id) }),
    };

    try {
      const created = await trackBet.mutateAsync(payload);
      // The SERVER decides whether the bet can settle itself: when no game id
      // was sent, it matches the next unplayed meeting of the two sides
      // (backend/core/bet_linking.py). So the answer comes from the response,
      // not from whether this screen happened to know the game.
      setToast({
        tone: "positive",
        message: created?.auto_resolvable
          ? `Bet tracked — it'll settle itself after the game${
              created.game_date ? ` on ${created.game_date}` : ""
            }.`
          : "Bet tracked. No upcoming game between these two sides was found, so you'll need to set the result yourself.",
      });
    } catch (err) {
      setToast({ tone: "negative", message: err.message || "Could not track bet." });
    }
  };

  useEffect(() => {
    if (!toast) return undefined;
    const id = setTimeout(() => setToast(null), 4500);
    return () => clearTimeout(id);
  }, [toast]);

  const rosterError = teams.isError || players.isError;

  return (
    <div className="space-y-4">
      <PageHeader title="Find a projection" subtitle="Any player or team against any opponent - for players outside this week's games, or a hypothetical matchup." className="mb-2" />
      <Card>
        <CardBody className="space-y-5">
          {/* Player / Team mode */}
          <div
            role="radiogroup"
            aria-label="Projection subject"
            className="flex gap-0.5 rounded-lg border border-line bg-canvas p-0.5"
          >
            {["player", "team"].map((m) => (
              <button
                key={m}
                type="button"
                role="radio"
                aria-checked={mode === m}
                onClick={() => handleModeChange(m)}
                className={cn(
                  "flex-1 rounded-md py-2 text-sm font-medium capitalize transition-colors",
                  mode === m
                    ? "bg-accent text-accent-fg"
                    : "text-muted hover:bg-elevated hover:text-content"
                )}
              >
                {m}
              </button>
            ))}
          </div>

          {rosterError && !fromMatchup ? (
            <EmptyState
              icon={AlertCircle}
              tone="negative"
              title="Couldn't load rosters"
              description={
                teams.error?.message || players.error?.message || "The API may be unreachable."
              }
              action={
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    teams.refetch();
                    players.refetch();
                  }}
                >
                  Retry
                </Button>
              }
            />
          ) : (
            <form onSubmit={handleSubmit} className="space-y-5">
              {fromMatchup ? (
                <MatchupSubjectPicker
                  league={league}
                  mode={mode}
                  matchup={matchup}
                  onMatchupChange={setMatchup}
                  subject={subject}
                  onSubjectChange={setSubject}
                />
              ) : (
                <>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Combobox
                      label={mode === "player" ? "Player" : "Team"}
                      options={subjectOptions}
                      value={subject}
                      onSelect={setSubject}
                      disabled={teams.isLoading || players.isLoading}
                    />
                    <Combobox
                      label="Opponent"
                      options={opponentOptions}
                      value={manualOpponent}
                      onSelect={setManualOpponent}
                      disabled={teams.isLoading}
                    />
                  </div>

                  <div>
                    <span className="mb-1.5 block text-sm font-medium text-muted">Location</span>
                    <div
                      role="radiogroup"
                      aria-label="Location"
                      className="flex gap-0.5 rounded-lg border border-line bg-canvas p-0.5"
                    >
                      {[
                        { value: true, label: "Home", icon: Home },
                        { value: false, label: "Away", icon: Plane },
                      ].map(({ value, label, icon: Icon }) => (
                        <button
                          key={label}
                          type="button"
                          role="radio"
                          aria-checked={manualIsHome === value}
                          onClick={() => setManualIsHome(value)}
                          className={cn(
                            "flex flex-1 items-center justify-center gap-1.5 rounded-md py-2 text-sm font-medium transition-colors",
                            manualIsHome === value
                              ? "bg-accent text-accent-fg"
                              : "text-muted hover:bg-elevated hover:text-content"
                          )}
                        >
                          <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>
                </>
              )}

              {formError ? (
                <p role="alert" className="text-sm text-negative">
                  {formError}
                </p>
              ) : null}

              <Button type="submit" size="lg" className="w-full" loading={summary.isFetching}>
                {summary.isFetching ? "Calculating…" : "Get projection summary"}
              </Button>

              <button
                type="button"
                onClick={() => handleSourceChange(fromMatchup ? "manual" : "matchup")}
                className="w-full rounded text-center text-xs text-subtle underline-offset-2 hover:text-content hover:underline"
              >
                {fromMatchup
                  ? "Player not in a scheduled game? Choose manually"
                  : "Back to picking from a matchup"}
              </button>
            </form>
          )}
        </CardBody>
      </Card>

      {!submitted && !(rosterError && !fromMatchup) ? (
        <Card>
          <EmptyState
            title="No projection yet"
            description={
              fromMatchup
                ? `Pick a matchup and a ${mode} above, then run the projection to see stat-by-stat breakdowns.`
                : `Choose a ${mode} and an opponent above, then run the projection to see stat-by-stat breakdowns.`
            }
          />
        </Card>
      ) : null}

      {submitted ? (
        <ProjectionResultDisplay
          league={league}
          isTeam={mode === "team"}
          summaryQuery={summary}
          detailQuery={detail}
          selectedProp={selectedProp}
          onPropSelect={handlePropSelect}
          line={line}
          setLine={setLine}
          betDirection={betDirection}
          setBetDirection={setBetDirection}
          isLoggedIn={isAuthenticated}
          onTrackBet={handleTrackBet}
          isTrackingBet={trackBet.isPending}
        />
      ) : null}

      {toast ? (
        <div
          role="status"
          aria-live="polite"
          className={cn(
            "fixed bottom-4 left-1/2 z-50 max-w-[90vw] -translate-x-1/2 animate-fade-in rounded-lg border px-4 py-2.5 text-sm font-medium shadow-lg",
            toast.tone === "positive"
              ? "border-positive/30 bg-surface text-positive"
              : "border-negative/30 bg-surface text-negative"
          )}
        >
          {toast.message}
        </div>
      ) : null}
    </div>
  );
}
