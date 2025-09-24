// src/App.jsx
import React, { useState, useEffect } from "react";
import { BrowserRouter as Router, Routes, Route } from "react-router-dom";

import Sidebar from "./components/Sidebar";
import Navbar from "./components/Navbar";
import ErrorBoundary from "./components/ErrorBoundary";

import ProjectionPage from "./pages/ProjectionPage";
import BetHistoryPage from "./pages/BetHistoryPage";
import SettingsPage from "./pages/SettingsPage";

import { api } from "./services/api";
import { useAuth } from "./hooks/useAuth";
import "./styles/globals.css";

function App() {
  const { token, user, isAuthenticated, loading } = useAuth();
  const [league, setLeague] = useState("nba");
  const [teams, setTeams] = useState([]);
  const [players, setPlayers] = useState([]);
  const [bets, setBets] = useState([]);
  const [clearProjectionInputs, setClearProjectionInputs] = useState(false);

  const fetchInitialData = async () => {
    try {
      const [teamsRes, playersRes] = await Promise.all([
        api.get(league === "nba" ? "/teams" : "/nfl/teams"),
        api.get(league === "nba" ? "/players" : "/nfl/players"),
      ]);
      
      setTeams(teamsRes || []);
      
      // Filter NFL players to only include offensive skill positions
      let filteredPlayers = playersRes || [];
      if (league === "nfl") {
        const offensivePositions = ["QB", "RB", "WR", "TE"];
        filteredPlayers = filteredPlayers.filter(player => 
          offensivePositions.includes(player.position)
        );
      }
      
      setPlayers(filteredPlayers.sort((a, b) => {
        const nameA = a.full_name || a.display_name || '';
        const nameB = b.full_name || b.display_name || '';
        return nameA.localeCompare(nameB);
      }));
    } catch (err) {
      console.error("Failed to fetch initial data", err);
      setTeams([]);
      setPlayers([]);
    }
  };

  useEffect(() => {
    fetchInitialData();
    setClearProjectionInputs(true);
  }, [league]);

  useEffect(() => {
    if (clearProjectionInputs) {
      setClearProjectionInputs(false);
    }
  }, [clearProjectionInputs]);

  // Loading state while Firebase initializes
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-black text-white">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-indigo-500 mx-auto mb-4"></div>
          <p>Loading...</p>
        </div>
      </div>
    );
  }

  return (
    <Router>
      <div className="min-h-screen flex bg-black text-white font-sans">
        <Sidebar league={league} setLeague={setLeague} isAuthenticated={isAuthenticated} user={user} />
        <div className="flex-1 flex flex-col">
          <Navbar isAuthenticated={isAuthenticated} user={user} />
          <main className="p-8 flex-1 overflow-auto">
            <Routes>
              <Route
                path="/"
                element={
                  <ErrorBoundary>
                  <ProjectionPage
                    teams={teams}
                    players={players}
                    league={league}
                    token={token}
                    isAuthenticated={isAuthenticated}
                    clearInputs={clearProjectionInputs}
                  />
                  </ErrorBoundary>
                }
              />
              <Route
                path="/history"
                element={<BetHistoryPage token={token} isAuthenticated={isAuthenticated} />}
              />
              <Route path="/settings" element={<SettingsPage />} />
            </Routes>
          </main>
        </div>
      </div>
    </Router>
  );
}

export default App;
