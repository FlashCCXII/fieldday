// src/pages/BetHistoryPage.jsx
import React, { useEffect, useState } from "react";
import { api } from "../services/api";

const BetHistoryPage = ({ bets, token, isAuthenticated }) => {
  const [loading, setLoading] = useState(false);
  const [userBets, setUserBets] = useState(bets || []);

  const refreshBets = async () => {
    if (!isAuthenticated || !token) return;
    
    setLoading(true);
    try {
      const response = await api.get("/bets/me", token);
      setUserBets(response);
    } catch (error) {
      console.error("Failed to fetch bets:", error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refreshBets();
  }, [isAuthenticated, token]);

  if (loading) return <p>Loading bet history...</p>;

  return (
    <div className="bg-gray-800 p-6 rounded-lg shadow-lg border border-gray-700">
      <h2 className="text-2xl font-bold mb-4 text-indigo-400">Your Tracked Bets</h2>
      {userBets.length === 0 ? (
        <p className="text-gray-400">You haven't tracked any bets yet.</p>
      ) : (
        <ul className="space-y-4">
          {userBets.map((bet) => (
            <li key={bet.id} className="bg-gray-900 p-4 rounded-lg border border-gray-700">
              <p className="font-bold text-lg">{bet.player_name || bet.team_name}</p>
              <p className="text-md text-indigo-300">
                {bet.prop_type} {bet.direction} {bet.line}
              </p>
              <p className="text-sm text-gray-400 mt-1">vs {bet.opponent_name || "N/A"}</p>
              <p
                className={`text-sm font-semibold mt-2 ${
                  bet.status === "WON"
                    ? "text-green-400"
                    : bet.status === "LOST"
                    ? "text-red-400"
                    : "text-gray-400"
                }`}
              >
                Status: {bet.status}
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

export default BetHistoryPage;
