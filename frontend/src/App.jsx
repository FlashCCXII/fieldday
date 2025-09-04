// src/App.jsx
// Final version with a complete UI/UX overhaul.
// Features a new sidebar layout, a modern dark theme, icons, and improved components.

import React, { useState, useEffect, useRef, useMemo } from 'react';
import axios from 'axios';

const API_URL = 'http://127.0.0.1:8000';

// --- API Service ---
const api = axios.create({
  baseURL: API_URL,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('authToken');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
}, (error) => {
  return Promise.reject(error);
});

// --- SVG Icons ---
const BasketballIcon = () => (
  <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="10"></circle><line x1="4.93" y1="4.93" x2="19.07" y2="19.07"></line><line x1="19.07" y1="4.93" x2="4.93" y2="19.07"></line>
  </svg>
);

const LogoutIcon = () => (
    <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"></path><polyline points="16 17 21 12 16 7"></polyline><line x1="21" y1="12" x2="9" y2="12"></line>
    </svg>
);


// --- Reusable UI Components ---

const SearchableInput = ({ label, options, onSelect, disabled, value }) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [filteredOptions, setFilteredOptions] = useState([]);
  const [isOpen, setIsOpen] = useState(false);
  const wrapperRef = useRef(null);

  useEffect(() => {
    setSearchTerm(value ? value.full_name : '');
  }, [value]);

  useEffect(() => {
    if (searchTerm) {
      const lowercasedTerm = searchTerm.toLowerCase();
      setFilteredOptions(
        options.filter(option =>
          option.full_name.toLowerCase().includes(lowercasedTerm)
        ).slice(0, 10)
      );
    } else {
      setFilteredOptions([]);
    }
  }, [searchTerm, options]);

  useEffect(() => {
    function handleClickOutside(event) {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [wrapperRef]);

  const handleSelect = (option) => {
    onSelect(option);
    setSearchTerm(option.full_name);
    setIsOpen(false);
  };
  
  const handleChange = (e) => {
    setSearchTerm(e.target.value);
    if (!isOpen) setIsOpen(true);
    if (e.target.value === '') onSelect(null);
  }

  return (
    <div className="w-full relative" ref={wrapperRef}>
      <label className="block text-sm font-medium text-gray-400 mb-1">{label}</label>
      <input
        type="text"
        value={searchTerm}
        onChange={handleChange}
        onFocus={() => setIsOpen(true)}
        disabled={disabled}
        placeholder={`Search for a ${label.toLowerCase()}...`}
        className="w-full p-3 bg-gray-800 border border-gray-700 rounded-lg shadow-sm focus:ring-indigo-500 focus:border-indigo-500 transition"
      />
      {isOpen && searchTerm && (
        <ul className="absolute z-10 w-full bg-gray-800 border border-gray-700 rounded-md mt-1 max-h-60 overflow-y-auto shadow-lg">
          {filteredOptions.length > 0 ? (
            filteredOptions.map((option) => (
              <li key={option.id} onClick={() => handleSelect(option)} className="px-4 py-2 hover:bg-indigo-600 cursor-pointer">
                {option.full_name}
              </li>
            ))
          ) : (
            <li className="px-4 py-2 text-gray-500">No results found</li>
          )}
        </ul>
      )}
    </div>
  );
};

const ProjectionDisplay = ({ data, onTrackBet, isLoggedIn, line, setLine, betDirection, setBetDirection, selectedProp }) => {
  if (!data) return null;
  
  const formattedProjectedStat = selectedProp === 'SPREAD' 
    ? (data.projected_stat > 0 ? `+${data.projected_stat}` : data.projected_stat)
    : data.projected_stat;

  return (
    <div className="mt-8 bg-gray-900 border border-gray-700 p-6 rounded-lg shadow-xl animate-fade-in">
      <h3 className="text-xl font-bold text-center mb-6 text-indigo-400">Projection Result</h3>
      <div className="grid grid-cols-3 gap-4 text-center">
        <div>
          <p className="text-xs text-gray-400 uppercase tracking-wider">Lower Bound</p>
          <p className="text-2xl font-semibold text-red-400">{data.lower_bound > 0 && selectedProp === 'SPREAD' ? `+${data.lower_bound}` : data.lower_bound}</p>
        </div>
        <div className="border-l border-r border-gray-700">
          <p className="text-xs text-gray-400 uppercase tracking-wider">Projected Stat</p>
          <p className="text-4xl font-bold text-indigo-400">{formattedProjectedStat}</p>
        </div>
        <div>
          <p className="text-xs text-gray-400 uppercase tracking-wider">Upper Bound</p>
          <p className="text-2xl font-semibold text-blue-400">{data.upper_bound > 0 && selectedProp === 'SPREAD' ? `+${data.upper_bound}`: data.upper_bound}</p>
        </div>
      </div>
      <div className="mt-6 border-t border-gray-700 pt-4 text-sm text-gray-300 space-y-2">
        <p className="font-semibold text-gray-400">Analysis Breakdown:</p>
        {selectedProp === 'SPREAD' ? (
          <>
            <p>- Team Projected Score: <span className="font-mono text-indigo-300">{data.analysis.team_projected_score}</span></p>
            <p>- Opponent Projected Score: <span className="font-mono text-indigo-300">{data.analysis.opponent_projected_score}</span></p>
          </>
        ) : (
          <>
            <p>- Recent 10 Game Avg: <span className="font-mono text-indigo-300">{data.analysis.recent_avg}</span></p>
            <p>- Last 4 vs Opponent Avg: <span className="font-mono text-indigo-300">{data.analysis.vs_opponent_avg}</span></p>
            <p>- Home/Away Avg: <span className="font-mono text-indigo-300">{data.analysis.home_avg} / {data.analysis.away_avg}</span></p>
            <p>- Games in Analysis Pool: <span className="font-mono text-indigo-300">{data.analysis.games_in_pool}</span></p>
          </>
        )}
      </div>
      {isLoggedIn && (
        <div className="mt-6 space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-400 mb-2">Betting Line</label>
              <div className="flex gap-2">
                 <input
                    type="number"
                    value={line}
                    onChange={(e) => setLine(e.target.value)}
                    className="flex-grow p-3 bg-gray-800 border border-gray-700 rounded-lg shadow-sm focus:ring-indigo-500 focus:border-indigo-500 transition"
                    placeholder="e.g., 25.5"
                  />
                  <div className="flex rounded-lg shadow-sm">
                    <button onClick={() => setBetDirection('OVER')} className={`px-4 py-2 rounded-l-lg transition ${betDirection === 'OVER' ? 'bg-indigo-600 text-white' : 'bg-gray-700 hover:bg-gray-600'}`}>Over</button>
                    <button onClick={() => setBetDirection('UNDER')} className={`px-4 py-2 rounded-r-lg transition ${betDirection === 'UNDER' ? 'bg-indigo-600 text-white' : 'bg-gray-700 hover:bg-gray-600'}`}>Under</button>
                  </div>
              </div>
            </div>
            <button
              onClick={onTrackBet}
              disabled={!line}
              className="w-full p-3 bg-blue-600 text-white font-bold rounded-lg hover:bg-blue-700 disabled:bg-gray-600 disabled:cursor-not-allowed transition shadow-lg"
            >
              Track This Bet
            </button>
        </div>
      )}
    </div>
  );
};

const AuthModal = ({ mode, setMode, onLogin }) => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setMessage('');
    try {
      if (mode === 'signup') {
        await api.post('/users/signup', { email, password });
        setMessage('Sign up successful! Please log in.');
        setMode('login');
      } else {
        const formData = new URLSearchParams();
        formData.append('username', email);
        formData.append('password', password);
        const response = await api.post('/token', formData);
        onLogin(response.data.access_token);
        setMode(null);
      }
    } catch (err) {
      setError(err.response?.data?.detail || `An error occurred during ${mode}.`);
    }
  };

  if (!mode) return null;

  return (
    <div className="fixed inset-0 bg-black bg-opacity-75 flex items-center justify-center z-50 animate-fade-in">
      <div className="bg-gray-800 p-8 rounded-lg shadow-xl w-full max-w-sm border border-gray-700">
        <h2 className="text-2xl font-bold text-center mb-6">{mode === 'signup' ? 'Create Account' : 'Log In'}</h2>
        <form onSubmit={handleSubmit} className="space-y-4">
          <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required className="w-full p-3 bg-gray-700 border border-gray-600 rounded-lg" />
          <input type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required className="w-full p-3 bg-gray-700 border border-gray-600 rounded-lg" />
          <button type="submit" className="w-full p-3 bg-indigo-600 font-bold rounded-lg hover:bg-indigo-700 transition">
            {mode === 'signup' ? 'Sign Up' : 'Log In'}
          </button>
        </form>
        {error && <p className="text-red-400 text-center mt-4">{error}</p>}
        {message && <p className="text-green-400 text-center mt-4">{message}</p>}
        <button onClick={() => setMode(null)} className="w-full mt-4 text-gray-400 hover:text-white">Cancel</button>
      </div>
    </div>
  );
};

const LoadingSkeleton = () => (
    <div className="bg-gray-800 p-6 rounded-lg shadow-lg animate-pulse">
        <div className="space-y-6">
            <div className="h-10 bg-gray-700 rounded w-full"></div>
            <div className="h-6 bg-gray-700 rounded w-1/4"></div>
            <div className="h-12 bg-gray-700 rounded"></div>
            <div className="h-6 bg-gray-700 rounded w-1/4"></div>
            <div className="h-12 bg-gray-700 rounded"></div>
            <div className="h-6 bg-gray-700 rounded w-1/4"></div>
            <div className="grid grid-cols-5 gap-2">
                <div className="h-12 bg-gray-700 rounded"></div>
                <div className="h-12 bg-gray-700 rounded"></div>
                <div className="h-12 bg-gray-700 rounded"></div>
                <div className="h-12 bg-gray-700 rounded"></div>
                <div className="h-12 bg-gray-700 rounded"></div>
            </div>
            <div className="h-14 bg-gray-700 rounded"></div>
        </div>
    </div>
);


// --- Page Components ---

const ProjectionPage = ({ teams, players, loading, error, setError, isLoggedIn, onBetTracked }) => {
  const [projectionMode, setProjectionMode] = useState('player');
  const [selectedPlayer, setSelectedPlayer] = useState(null);
  const [selectedTeam, setSelectedTeam] = useState(null);
  const [selectedOpponent, setSelectedOpponent] = useState(null);
  const [selectedProp, setSelectedProp] = useState('PTS');
  const [projection, setProjection] = useState(null);
  const [line, setLine] = useState('');
  const [betDirection, setBetDirection] = useState('OVER');
  const [isCalculating, setIsCalculating] = useState(false);

  const playerPropOptions = { PTS: "Points", REB: "Rebounds", AST: "Assists", STL: "Steals", BLK: "Blocks", FGM: "FGM", FGA: "FGA", "3PM": "3PM", "3PA": "3PA", TOV: "Turnovers" };
  const teamPropOptions = { TEAM_POINTS: "Points", TEAM_REB: "Rebounds", TEAM_AST: "Assists", COMBINED_SCORE: "Total Score", SPREAD: "Spread" };

  useEffect(() => {
    if (selectedTeam && selectedOpponent && selectedTeam.id === selectedOpponent.id) {
      setSelectedOpponent(null);
    }
  }, [selectedTeam, selectedOpponent]);

  const opponentOptions = useMemo(() => {
    if (projectionMode === 'team' && selectedTeam) {
      return teams.filter(t => t.id !== selectedTeam.id);
    }
    return teams;
  }, [teams, selectedTeam, projectionMode]);

  const handleGetProjection = async () => {
    const isPlayerMode = projectionMode === 'player';
    if ((isPlayerMode && !selectedPlayer) || (!isPlayerMode && !selectedTeam) || !selectedOpponent || !selectedProp) {
      alert('Please make all selections.');
      return;
    }
    setIsCalculating(true);
    setProjection(null);
    setError(null);

    try {
      const endpoint = isPlayerMode ? '/projections' : '/team-projections';
      const params = isPlayerMode
        ? { player_id: selectedPlayer.id, opponent_team_id: selectedOpponent.id, prop_type: selectedProp }
        : { team_id: selectedTeam.id, opponent_team_id: selectedOpponent.id, prop_type: selectedProp };

      const response = await api.post(endpoint, null, { params });
      setProjection(response.data);
    } catch (err) {
      setError(err.response?.data?.detail || 'An error occurred.');
    } finally {
        setIsCalculating(false);
    }
  };

  const handleTrackBet = async () => {
    const isPlayerMode = projectionMode === 'player';
    const payload = {
      prop_type: selectedProp,
      line: parseFloat(line),
      direction: betDirection,
    };
    if (isPlayerMode) {
      payload.player_id = selectedPlayer.id;
    } else {
      payload.team_id = selectedTeam.id;
    }

    try {
      await api.post('/bets', payload);
      alert("Bet successfully tracked!");
      onBetTracked(); 
      setProjection(null);
      setLine('');
    } catch (error) {
      alert("Failed to track bet. Please try again.");
    }
  };

  const currentPropOptions = projectionMode === 'player' ? playerPropOptions : teamPropOptions;
  
  const resetSelections = () => {
    setSelectedPlayer(null);
    setSelectedTeam(null);
    setSelectedOpponent(null);
    setProjection(null);
    setLine('');
    setSelectedProp(projectionMode === 'player' ? 'PTS' : 'TEAM_POINTS');
  };
  
  const handleModeChange = (mode) => {
    setProjectionMode(mode);
    resetSelections();
  }

  if (loading) return <LoadingSkeleton />;

  return (
    <main className="bg-gray-800 p-6 rounded-lg shadow-lg border border-gray-700">
      <div className="mb-6 flex justify-center bg-gray-900 rounded-lg p-1">
        <button onClick={() => handleModeChange('player')} className={`w-1/2 py-2 rounded-md font-semibold transition ${projectionMode === 'player' ? 'bg-indigo-600 text-white' : 'text-gray-400'}`}>Player</button>
        <button onClick={() => handleModeChange('team')} className={`w-1/2 py-2 rounded-md font-semibold transition ${projectionMode === 'team' ? 'bg-indigo-600 text-white' : 'text-gray-400'}`}>Team</button>
      </div>

      <div className="space-y-6">
        {projectionMode === 'player' ? (
          <SearchableInput label="Player" options={players} value={selectedPlayer} onSelect={setSelectedPlayer} disabled={loading} />
        ) : (
          <SearchableInput label="Team" options={teams} value={selectedTeam} onSelect={setSelectedTeam} disabled={loading} />
        )}
        <SearchableInput label="Opponent" options={opponentOptions} value={selectedOpponent} onSelect={setSelectedOpponent} disabled={loading} />
        
        <div>
          <label className="block text-sm font-medium text-gray-400 mb-2">Prop Type</label>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-2">
            {Object.entries(currentPropOptions).map(([key, value]) => (
              <button key={key} onClick={() => setSelectedProp(key)} disabled={loading} className={`p-3 rounded-md text-center text-sm font-semibold transition ${selectedProp === key ? 'bg-indigo-500 text-white shadow-md' : 'bg-gray-700 hover:bg-gray-600'}`}>
                {value}
              </button>
            ))}
          </div>
        </div>

        <button onClick={handleGetProjection} disabled={isCalculating || (projectionMode === 'player' && !selectedPlayer) || (projectionMode === 'team' && !selectedTeam) || !selectedOpponent} className="w-full p-4 bg-purple-600 text-white font-bold rounded-lg hover:bg-purple-700 disabled:bg-gray-600 disabled:cursor-not-allowed transition shadow-lg">
          {isCalculating ? 'Calculating...' : 'Get Projection'}
        </button>
      </div>
      {error && <p className="text-red-400 text-center mt-4">{error}</p>}
      {projection && <ProjectionDisplay data={projection} onTrackBet={handleTrackBet} isLoggedIn={isLoggedIn} line={line} setLine={setLine} betDirection={betDirection} setBetDirection={setBetDirection} selectedProp={selectedProp} />}
    </main>
  );
};

const BetHistoryPage = ({ refreshKey }) => {
  const [bets, setBets] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchBets = async () => {
      setLoading(true);
      try {
        const response = await api.get('/bets/me');
        setBets(response.data);
      } catch (error) {
        console.error("Failed to fetch bets", error);
      } finally {
        setLoading(false);
      }
    };
    fetchBets();
  }, [refreshKey]);

  if (loading) return <p className="text-center">Loading bet history...</p>;

  return (
    <div className="bg-gray-800 p-6 rounded-lg shadow-lg border border-gray-700">
      <h2 className="text-2xl font-bold mb-4 text-indigo-400">Your Tracked Bets</h2>
      {bets.length === 0 ? (
        <p className="text-gray-400">You haven't tracked any bets yet.</p>
      ) : (
        <ul className="space-y-4">
          {bets.map(bet => (
            <li key={bet.id} className="bg-gray-900 p-4 rounded-lg border border-gray-700">
              <p className="font-semibold text-white">{bet.player_name || bet.team_name}</p>
              <p className="text-lg text-indigo-300">{bet.prop_type.replace(/_/g, ' ')} {bet.direction} {bet.line}</p>
              <p className="text-sm text-gray-400">Status: <span className="font-semibold text-yellow-400">{bet.status}</span></p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};


// --- Main App Component ---

function App() {
  const [teams, setTeams] = useState([]);
  const [players, setPlayers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [token, setToken] = useState(localStorage.getItem('authToken'));
  const [authMode, setAuthMode] = useState(null);
  const [currentPage, setCurrentPage] = useState('projections');
  const [betHistoryRefreshKey, setBetHistoryRefreshKey] = useState(0);

  useEffect(() => {
    const fetchInitialData = async () => {
      try {
        setLoading(true);
        const teamsResponse = await api.get('/teams');
        const playersResponse = await api.get('/players');
        const sortedPlayers = playersResponse.data.sort((a, b) => a.full_name.localeCompare(b.full_name));
        setTeams(teamsResponse.data);
        setPlayers(sortedPlayers);
      } catch (err) {
        setError('Failed to load initial data. Is the backend running?');
      } finally {
        setLoading(false);
      }
    };
    fetchInitialData();
  }, []);

  const handleLogin = (newToken) => {
    localStorage.setItem('authToken', newToken);
    setToken(newToken);
  };

  const handleLogout = () => {
    localStorage.removeItem('authToken');
    setToken(null);
    setCurrentPage('projections');
  };
  
  const handleBetTracked = () => {
    setBetHistoryRefreshKey(prevKey => prevKey + 1);
  };

  return (
    <div className="min-h-screen bg-black text-gray-200 font-sans">
        <div className="flex">
            {/* Sidebar */}
            <aside className="w-64 bg-gray-900 p-6 border-r border-gray-800 min-h-screen flex flex-col justify-between">
                <div>
                    <h1 className="text-2xl font-bold text-white mb-8">Field Day</h1>
                    <nav className="space-y-2">
                        <a href="#" className="flex items-center gap-3 px-4 py-2 rounded-lg bg-indigo-600 text-white">
                            <BasketballIcon />
                            <span>Basketball</span>
                        </a>
                        {/* Future sports can be added here */}
                    </nav>
                </div>
                {token && (
                    <button onClick={handleLogout} className="flex items-center gap-3 w-full text-left px-4 py-2 rounded-lg hover:bg-red-600 text-gray-300">
                        <LogoutIcon />
                        <span>Logout</span>
                    </button>
                )}
            </aside>

            {/* Main Content */}
            <div className="flex-1 p-8">
                <header className="flex justify-between items-center mb-8">
                    <div>
                        <h2 className="text-3xl font-bold">Projections</h2>
                        <p className="text-gray-400">Player & Team Prop Projection Engine</p>
                    </div>
                    <div>
                         {token ? (
                            <button onClick={() => setCurrentPage(currentPage === 'history' ? 'projections' : 'history')} className="bg-gray-800 px-6 py-3 rounded-lg font-semibold hover:bg-gray-700 transition">
                                {currentPage === 'history' ? 'View Projections' : 'View Bet History'}
                            </button>
                        ) : (
                          <>
                            <button onClick={() => setAuthMode('login')} className="bg-indigo-600 px-6 py-3 rounded-lg font-semibold hover:bg-indigo-700 transition">Login</button>
                            <button onClick={() => setAuthMode('signup')} className="ml-4 bg-gray-800 px-6 py-3 rounded-lg font-semibold hover:bg-gray-700 transition">Sign Up</button>
                          </>
                        )}
                    </div>
                </header>
                
                <AuthModal mode={authMode} setMode={setAuthMode} onLogin={handleLogin} />
                
                {currentPage === 'projections' && <ProjectionPage teams={teams} players={players} loading={loading} error={error} setError={setError} isLoggedIn={!!token} onBetTracked={handleBetTracked} />}
                {currentPage === 'history' && token && <BetHistoryPage refreshKey={betHistoryRefreshKey} />}

            </div>
        </div>
    </div>
  );
}

export default App;
