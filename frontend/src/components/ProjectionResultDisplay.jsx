// src/components/ProjectionResultDisplay.jsx
import React from 'react';
import LikelihoodDisplay from './LikelihoodDisplay';

const ProjectionResultDisplay = ({ 
  summaryData, 
  detailData, 
  isTeam, 
  league,
  onPropSelect, 
  selectedProp, 
  onTrackBet, 
  isLoggedIn, 
  line, 
  setLine, 
  betDirection, 
  setBetDirection, 
  selectedTeam, 
  selectedOpponent,
  isCalculatingLikelihood = false
}) => {
  if (!summaryData) return null;

    const allStats = isTeam ? (
      league === "nfl" ? {
        // NFL Team Stats
        TEAM_POINTS: "Points",
        TOTAL_YARDS: "Total Yards",
        PASSING_YARDS: "Pass Yards",
        RUSHING_YARDS: "Rush Yards",
        COMBINED_SCORE: "Combined Score",
        SPREAD: "Spread",
        MONEYLINE: "Winner"
      } : {
        // NBA Team Stats
        TEAM_POINTS: "Points",
        TEAM_REB: "Rebounds", 
        TEAM_AST: "Assists",
        SPREAD: "Spread",
        MONEYLINE: "Winner",
        COMBINED_SCORE: "Total"
      }
    ) : (
    league === "nfl" ? {
      // NFL Player Stats
      PASS_ATTEMPTS: "Pass Attempts",
      PASS_COMPLETIONS: "Completions",
      PASSING_YARDS: "Pass Yards",
      PASSING_TDS: "Pass TDs",
      INTERCEPTIONS: "INTs",
      RUSHING_ATTEMPTS: "Rush Attempts",
      RUSHING_YARDS: "Rush Yards",
      RUSHING_TDS: "Rush TDs",
      RECEPTIONS: "Receptions",
      RECEIVING_YARDS: "Rec Yards",
      RECEIVING_TDS: "Rec TDs",
      FUMBLES_LOST: "Fumbles"
    } : {
      // NBA Player Stats
      PTS: "Points",
      REB: "Rebounds",
      AST: "Assists", 
      STL: "Steals",
      BLK: "Blocks",
      FGM: "FGM",
      FGA: "FGA",
      '3PM': "3PM",
      '3PA': "3PA",
      TOV: "Turnovers"
    }
  );

  const formatStat = (key, value) => {
    if (value === null || value === undefined) return 'N/A';
    if (value === 0 && (key === 'COMBINED_SCORE' || key === 'SPREAD')) return 'N/A';
    if (key === 'SPREAD') {
      // For spread: negative means favorite, positive means underdog
      return value > 0 ? `+${value}` : value;
    }
    return value;
  };

  const formattedProjectedStat = selectedProp && detailData ? (
    selectedProp === 'MONEYLINE' ? detailData.analysis.winner_name : formatStat(selectedProp, detailData.projected_stat)
  ) : '';

  return (
    <div className="mt-8 bg-gray-900 border border-gray-700 p-6 rounded-lg shadow-xl animate-fade-in">
      <h3 className="text-xl font-bold text-center mb-4 text-indigo-400">Projection Summary</h3>
      <p className="text-center text-sm text-gray-400 mb-6">Click a stat to see detailed analysis</p>
      
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2 text-center text-sm">
        {Object.entries(allStats).map(([key, value]) => (
          <div 
            key={key} 
            className={`cursor-pointer p-3 rounded-lg transition ${selectedProp === key ? 'bg-indigo-600 text-white' : 'bg-gray-800 hover:bg-gray-700'}`}
            onClick={() => onPropSelect(key)}
          >
            <p className="text-xs text-gray-400 uppercase tracking-wider">{value}</p>
            <p className="font-bold text-xl">
              {key === 'MONEYLINE' ? (summaryData.winner_name || summaryData.MONEYLINE || 'N/A') : formatStat(key, summaryData[key])}
            </p>
          </div>
        ))}
      </div>

      {selectedProp && detailData && (
        <div className="mt-6 border-t border-gray-700 pt-6">
          {detailData.likelihood && <LikelihoodDisplay likelihood={detailData.likelihood} />}
          
          <h3 className="text-xl font-bold text-center mb-4 text-indigo-400">
            Detailed Analysis: {allStats[selectedProp]}
          </h3>
          
          {selectedProp !== 'MONEYLINE' ? (
            <div className="grid grid-cols-3 gap-4 text-center">
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wider">Bust Projection</p>
                <p className="text-2xl font-semibold text-red-400">{formatStat(selectedProp, detailData.lower_bound)}</p>
              </div>
              <div className="border-l border-r border-gray-700">
                <p className="text-xs text-gray-400 uppercase tracking-wider">Projected Stat</p>
                <p className="text-4xl font-bold text-indigo-400">{formattedProjectedStat}</p>
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wider">Boom Projection</p>
                <p className="text-2xl font-semibold text-blue-400">{formatStat(selectedProp, detailData.upper_bound)}</p>
              </div>
            </div>
          ) : (
            <div className="text-center">
              <p className="text-xs text-gray-400 uppercase tracking-wider">Projected Winner</p>
              <p className="text-4xl font-bold text-indigo-400">{formattedProjectedStat}</p>
            </div>
          )}

        <div className="mt-6 border-t border-gray-700 pt-4 text-sm text-gray-300 space-y-2">
          <p className="font-semibold text-gray-400">Breakdown:</p>
          {isTeam && detailData.analysis.team_projected_score !== undefined && detailData.analysis.team_projected_score !== null ? (
            <>
              <p>- Team Projected Score: <span className="font-mono text-indigo-300">{Math.round(detailData.analysis.team_projected_score * 10) / 10}</span></p>
              <p>- Opponent Projected Score: <span className="font-mono text-indigo-300">{detailData.analysis.opponent_projected_score ? Math.round(detailData.analysis.opponent_projected_score * 10) / 10 : 'N/A'}</span></p>
            </>
          ) : (
            <>
              <p>- Recent 10 Game Avg: <span className="font-mono text-indigo-300">{detailData.analysis.recent_avg || 'N/A'}</span></p>
              <p>- Last 4 vs Opponent Avg: <span className="font-mono text-indigo-300">{detailData.analysis.vs_opponent_avg || 'N/A'}</span></p>
              <p>- Home/Away Avg: <span className="font-mono text-indigo-300">{detailData.analysis.home_avg || 'N/A'} / {detailData.analysis.away_avg || 'N/A'}</span></p>
            </>
          )}
        </div>

          {isLoggedIn && (
            <div className="mt-6">
              <label className="block text-sm font-medium text-gray-400 mb-2">Betting Line</label>
              <div className="flex gap-2">
                <input 
                  type="text" 
                  value={line} 
                  onChange={(e) => setLine(e.target.value)} 
                  className="flex-grow p-3 bg-gray-800 border border-gray-700 rounded-lg" 
                  placeholder={selectedProp === 'SPREAD' ? "e.g., -7.5" : "e.g., 25.5"} 
                />
                <div className="flex rounded-lg shadow-sm">
                  <button 
                    onClick={() => setBetDirection('OVER')} 
                    className={`px-4 py-2 rounded-l-lg transition ${betDirection === 'OVER' ? 'bg-indigo-600' : 'bg-gray-700'}`}
                  >
                    Over
                  </button>
                  <button 
                    onClick={() => setBetDirection('UNDER')} 
                    className={`px-4 py-2 rounded-r-lg transition ${betDirection === 'UNDER' ? 'bg-indigo-600' : 'bg-gray-700'}`}
                  >
                    Under
                  </button>
                </div>
              </div>
              
              {isCalculatingLikelihood && (
                <div className="mt-2 text-center">
                  <p className="text-sm text-yellow-400 animate-pulse">Calculating likelihood...</p>
                </div>
              )}
              
              <button 
                onClick={onTrackBet} 
                disabled={!line} 
                className="mt-4 w-full p-3 bg-blue-600 text-white font-bold rounded-lg hover:bg-blue-700 disabled:bg-gray-600 transition shadow-lg"
              >
                Track This Bet
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default ProjectionResultDisplay;