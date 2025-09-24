// src/pages/ProjectionPage.jsx
import React, { useState, useEffect } from "react";
import SearchableInput from "../components/SearchableInput";
import ProjectionResultDisplay from "../components/ProjectionResultDisplay";

function ProjectionPage({ teams = [], players = [], league, token, setToken, clearInputs }) {
  const [mode, setMode] = useState("player"); // 'player' or 'team'
  const [selectedPlayer, setSelectedPlayer] = useState(null);
  const [selectedTeam, setSelectedTeam] = useState(null);
  const [selectedOpponent, setSelectedOpponent] = useState(null);
  const [summaryData, setSummaryData] = useState(null);
  const [detailData, setDetailData] = useState(null);
  const [selectedProp, setSelectedProp] = useState(null);
  const [line, setLine] = useState("");
  const [betDirection, setBetDirection] = useState("OVER");
  const [isHome, setIsHome] = useState(true);
  const [isLoadingProjection, setIsLoadingProjection] = useState(false);
  const [isCalculatingLikelihood, setIsCalculatingLikelihood] = useState(false);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const handleModeChange = (newMode) => {
    setMode(newMode);
    setSelectedPlayer(null);
    setSelectedTeam(null);
    setSelectedOpponent(null);
    setSummaryData(null);
    setDetailData(null);
    setLine("");
    setSelectedProp(null);
  };

  // Clear inputs when league changes
  useEffect(() => {
    if (clearInputs) {
      setSelectedPlayer(null);
      setSelectedTeam(null);
      setSelectedOpponent(null);
      setSummaryData(null);
      setDetailData(null);
      setLine("");
      setSelectedProp(null);
    }
  }, [clearInputs]);

  const filteredOpponentOptions = (teams || []).filter(
    t => (mode === "team" && selectedTeam ? t.id !== selectedTeam.id : true)
  );

  const handleGetSummary = async () => {
    if ((mode === "player" && !selectedPlayer) || (mode === "team" && !selectedTeam) || !selectedOpponent) {
      alert("Please select a player/team and an opponent.");
      return;
    }

    setIsLoadingProjection(true);
    setError(null);
    setSelectedProp(null);
    setDetailData(null);
    setLine("");

    try {
      let endpoint, params;
      
      if (league === "nba") {
        endpoint = mode === "player" ? "/projections/summary" : "/team-projections/summary";
        params = new URLSearchParams({
          ...(mode === "player" ? { player_id: selectedPlayer.id } : { team_id: selectedTeam.id }),
          opponent_team_id: selectedOpponent.id,
          is_home: isHome
        }).toString();
      } else {
        // NFL summary endpoints (similar to NBA)
        endpoint = mode === "player" ? "/nfl/projections/summary/player" : "/nfl/projections/summary/team";
        params = new URLSearchParams({
          ...(mode === "player" ? { player_id: selectedPlayer.id } : { team_id: selectedTeam.id }),
          opponent_team_id: selectedOpponent.id,
          is_home: isHome
        }).toString();
      }

      const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";
      const res = await fetch(API_BASE + endpoint + "?" + params);
      if (!res.ok) throw new Error(`Error fetching summary: ${res.statusText}`);
      const data = await res.json();
      
      // Both NBA and NFL now work the same way
      setSummaryData(data);
    } catch (err) {
      console.error(err);
      setError(err.message || "Failed to fetch summary.");
    } finally {
      setIsLoadingProjection(false);
    }
  };

  const handlePropSelect = async (propKey) => {
    if (selectedProp === propKey) {
      setSelectedProp(null);
      setDetailData(null);
      setLine("");
      return;
    }

    setSelectedProp(propKey);
    await fetchDetailedProjection(propKey, line, betDirection);
  };

  const fetchDetailedProjection = async (propKey, lineValue, direction) => {
    if (!propKey) return;

    setIsLoadingProjection(true);
    setError(null);

    try {
      let endpoint, params;
      
      if (league === "nba") {
        endpoint = mode === "player" ? "/projections/player" : "/team-projections";
        params = new URLSearchParams({
          ...(mode === "player" ? { player_id: selectedPlayer.id } : { team_id: selectedTeam.id }),
          opponent_team_id: selectedOpponent.id,
          prop_type: propKey,
          is_home: isHome,
          ...(lineValue ? { line: lineValue } : {}),
          ...(lineValue ? { direction: direction } : {}),
        }).toString();
      } else {
        // NFL endpoints (now with is_home parameter)
        endpoint = mode === "player" ? "/nfl/projections/player" : "/nfl/projections/team";
        params = new URLSearchParams({
          ...(mode === "player" ? { player_id: selectedPlayer.id } : { team_id: selectedTeam.id }),
          opponent_team_id: selectedOpponent.id,
          prop_type: propKey,
          is_home: isHome,
          ...(lineValue ? { line: lineValue } : {}),
          ...(lineValue ? { direction: direction } : {}),
        }).toString();
      }

      const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";
      const res = await fetch(API_BASE + endpoint + "?" + params, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      });
      if (!res.ok) throw new Error(`Error fetching detail: ${res.statusText}`);
      const data = await res.json();
      setDetailData(data);
    } catch (err) {
      console.error(err);
      setError(err.message || "Failed to fetch details.");
      setSelectedProp(null);
    } finally {
      setIsLoadingProjection(false);
      setIsCalculatingLikelihood(false);
    }
  };

  // Re-fetch detailed projection when line or direction changes (with debounce for line input)
  useEffect(() => {
    if (selectedProp && line && betDirection) {
      // Only fetch if line is a valid number
      const lineNumber = parseFloat(line);
      if (!isNaN(lineNumber)) {
        setIsCalculatingLikelihood(true);
        const timeoutId = setTimeout(() => {
          fetchDetailedProjection(selectedProp, line, betDirection);
        }, 500); // Wait 500ms after user stops typing

        return () => {
          clearTimeout(timeoutId);
          setIsCalculatingLikelihood(false);
        };
      } else {
        setIsCalculatingLikelihood(false);
      }
    }
  }, [line]); // Only debounce line changes

  // Handle direction changes immediately (no debounce needed)
  useEffect(() => {
    if (selectedProp && line && betDirection) {
      const lineNumber = parseFloat(line);
      if (!isNaN(lineNumber)) {
        setIsCalculatingLikelihood(true);
        fetchDetailedProjection(selectedProp, line, betDirection);
      }
    }
  }, [betDirection]);

  const handleTrackBet = async () => {
    if (!selectedProp || !line) return alert("Enter a betting line to track this prop.");

    const payload = {
      sport: league === "nba" ? "BASKETBALL" : "FOOTBALL",
      prop_type: selectedProp,
      line: parseFloat(line),
      direction: betDirection,
      opponent_team_id: selectedOpponent.id,
      is_home: isHome,
      ...(mode === "player" 
        ? (league === "nba" 
          ? { basketball_player_id: selectedPlayer.id }
          : { nfl_player_id: selectedPlayer.id })
        : (league === "nba"
          ? { basketball_team_id: selectedTeam.id }
          : { nfl_team_id: selectedTeam.id }))
    };

    try {
      const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";
      const headers = { "Content-Type": "application/json" };
      
      // Add Authorization header if token is available
      if (token) {
        headers["Authorization"] = `Bearer ${token}`;
      }
      
      const res = await fetch(API_BASE + "/bets", {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      });
      
      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData.detail || "Failed to track bet");
      }
      
      alert("Bet tracked successfully!");
      // Optionally refresh data or update UI
    } catch (err) {
      alert(err.message || "Error tracking bet");
    }
  };

  return (
    <main className="bg-gray-800 p-6 rounded-lg shadow-lg border border-gray-700">
      <div className="space-y-6">

      {/* Mode Selection */}
      <div className="mb-6 flex justify-center bg-gray-900 rounded-lg p-1">
        <button onClick={() => handleModeChange("player")} className={`w-1/2 py-2 rounded-md font-semibold transition ${mode === "player" ? "bg-indigo-600 text-white" : "text-gray-400"}`}>Player</button>
        <button onClick={() => handleModeChange("team")} className={`w-1/2 py-2 rounded-md font-semibold transition ${mode === "team" ? "bg-indigo-600 text-white" : "text-gray-400"}`}>Team</button>
      </div>

      {/* Selectors */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {mode === "player" ? (
          <SearchableInput
            label="Player"
            options={players || []}
            onSelect={setSelectedPlayer}
            value={selectedPlayer}
          />
        ) : (
          <SearchableInput
            label="Team"
            options={teams || []}
            onSelect={setSelectedTeam}
            value={selectedTeam}
          />
        )}

        <SearchableInput
          label="Opponent Team"
          options={filteredOpponentOptions}
          onSelect={setSelectedOpponent}
          value={selectedOpponent}
        />
      </div>

      {/* Home/Away */}
      <div className="mb-6">
        <label className="block text-sm font-medium text-gray-400 mb-2">Location</label>
        <div className="flex rounded-lg shadow-sm">
          <button onClick={() => setIsHome(true)} className={`w-1/2 p-3 rounded-l-lg transition ${isHome ? "bg-indigo-600 text-white" : "bg-gray-700 hover:bg-gray-600"}`}>Home</button>
          <button onClick={() => setIsHome(false)} className={`w-1/2 p-3 rounded-r-lg transition ${!isHome ? "bg-indigo-600 text-white" : "bg-gray-700 hover:bg-gray-600"}`}>Away</button>
        </div>
      </div>

      {/* Get Summary Button */}
      <button onClick={handleGetSummary} disabled={isLoadingProjection} className="w-full p-4 bg-purple-600 text-white font-bold rounded-lg hover:bg-purple-700 disabled:bg-gray-600 disabled:cursor-not-allowed transition shadow-lg">
        {isLoadingProjection ? "Calculating..." : "Get Projection Summary"}
      </button>

      {error && <p className="text-red-400 text-center mt-4">{error}</p>}
      {isLoadingProjection && <p className="text-center mt-4">Calculating...</p>}
      
      {!isLoadingProjection && (
        <ProjectionResultDisplay
          summaryData={summaryData}
          detailData={detailData}
          isTeam={mode === "team"}
          league={league}
          onPropSelect={handlePropSelect}
          selectedProp={selectedProp}
          onTrackBet={handleTrackBet}
          isLoggedIn={!!token}
          line={line}
          setLine={setLine}
          betDirection={betDirection}
          setBetDirection={setBetDirection}
          selectedTeam={selectedTeam}
          selectedOpponent={selectedOpponent}
          isCalculatingLikelihood={isCalculatingLikelihood}
        />
      )}
      </div>
    </main>
  );
}

export default ProjectionPage;
