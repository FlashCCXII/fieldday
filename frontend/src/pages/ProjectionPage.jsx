// src/pages/ProjectionPage.jsx
import React, { useEffect, useMemo, useState } from "react";
import { AlertCircle, Home, Plane } from "lucide-react";

import Combobox from "../components/ui/Combobox.jsx";
import Button from "../components/ui/Button.jsx";
import Card, { CardBody } from "../components/ui/Card.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import ProjectionResultDisplay from "../components/ProjectionResultDisplay.jsx";
import { cn } from "../utils/cn.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useRosters, useProjectionSummary, useProjectionDetail } from "../hooks/useProjections.js";
import { useTrackBet } from "../hooks/useBets.js";

const DEBOUNCE_MS = 400;

export default function ProjectionPage({ league }) {
  const { isAuthenticated } = useAuth();

  const [mode, setMode] = useState("player");
  const [subject, setSubject] = useState(null);
  const [opponent, setOpponent] = useState(null);
  const [isHome, setIsHome] = useState(true);
  const [selectedProp, setSelectedProp] = useState(null);
  const [line, setLine] = useState("");
  const [debouncedLine, setDebouncedLine] = useState("");
  const [betDirection, setBetDirection] = useState("OVER");
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState(null);
  const [toast, setToast] = useState(null);

  const { teams, players } = useRosters(league);
  const trackBet = useTrackBet();

  const subjectOptions = mode === "player" ? players.data ?? [] : teams.data ?? [];
  const opponentOptions = useMemo(
    () => (teams.data ?? []).filter((t) => !(mode === "team" && subject && t.id === subject.id)),
    [teams.data, mode, subject]
  );

  const resetSelection = () => {
    setSubject(null);
    setOpponent(null);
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

  const detail = useProjectionDetail({
    league,
    mode,
    subject,
    opponent,
    isHome,
    propType: selectedProp,
    line: debouncedLine,
    direction: betDirection,
  });

  const handleModeChange = (nextMode) => {
    setMode(nextMode);
    resetSelection();
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    if (!subject || !opponent) {
      // Inline error rather than alert()
      setFormError(`Select a ${mode} and an opponent to continue.`);
      return;
    }
    setFormError(null);
    setSelectedProp(null);
    setLine("");
    setDebouncedLine("");
    setSubmitted(true);
  };

  const handlePropSelect = (propKey) => {
    setSelectedProp((current) => (current === propKey ? null : propKey));
  };

  const handleTrackBet = async () => {
    if (!selectedProp || !line) return;
    const payload = {
      sport: league === "nba" ? "BASKETBALL" : "FOOTBALL",
      prop_type: selectedProp,
      line: parseFloat(line),
      direction: betDirection,
      opponent_team_id: opponent.id,
      is_home: isHome,
      ...(mode === "player"
        ? league === "nba"
          ? { basketball_player_id: subject.id }
          : { nfl_player_id: subject.id }
        : league === "nba"
          ? { basketball_team_id: subject.id }
          : { nfl_team_id: subject.id }),
    };

    try {
      await trackBet.mutateAsync(payload);
      setToast({ tone: "positive", message: "Bet tracked." });
    } catch (err) {
      setToast({ tone: "negative", message: err.message || "Could not track bet." });
    }
  };

  useEffect(() => {
    if (!toast) return undefined;
    const id = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(id);
  }, [toast]);

  const rosterError = teams.isError || players.isError;

  return (
    <div className="space-y-4">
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

          {rosterError ? (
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
                  value={opponent}
                  onSelect={setOpponent}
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
                      aria-checked={isHome === value}
                      onClick={() => setIsHome(value)}
                      className={cn(
                        "flex flex-1 items-center justify-center gap-1.5 rounded-md py-2 text-sm font-medium transition-colors",
                        isHome === value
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

              {formError ? (
                <p role="alert" className="text-sm text-negative">
                  {formError}
                </p>
              ) : null}

              <Button type="submit" size="lg" className="w-full" loading={summary.isFetching}>
                {summary.isFetching ? "Calculating…" : "Get projection summary"}
              </Button>
            </form>
          )}
        </CardBody>
      </Card>

      {!submitted && !rosterError ? (
        <Card>
          <EmptyState
            title="No projection yet"
            description={`Choose a ${mode} and an opponent above, then run the projection to see stat-by-stat breakdowns.`}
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
            "fixed bottom-4 left-1/2 z-50 -translate-x-1/2 animate-fade-in rounded-lg border px-4 py-2.5 text-sm font-medium shadow-lg",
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
