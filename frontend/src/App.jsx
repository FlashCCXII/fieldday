// src/App.jsx

import React, { useState, useEffect, useRef } from 'react';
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


// --- Reusable UI Components ---

const SearchableInput = ({ label, options, onSelect, disabled }) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [filteredOptions, setFilteredOptions] = useState([]);
  const [isOpen, setIsOpen] = useState(false);
  const wrapperRef = useRef(null);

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
        placeholder={`-- Search for a ${label.toLowerCase()} --`}
        className="w-full p-3 bg-gray-700 border border-gray-600 rounded-md shadow-sm focus:ring-green-500 focus:border-green-500 transition"
      />
      {isOpen && searchTerm && (
        <ul className="absolute z-10 w-full bg-gray-700 border border-gray-600 rounded-md mt-1 max-h-60 overflow-y-auto shadow-lg">
          {filteredOptions.length > 0 ? (
            filteredOptions.map((option) => (
              <li key={option.id} onClick={() => handleSelect(option)} className="px-4 py-2 hover:bg-green-600 cursor-pointer">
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

const ProjectionDisplay = ({ data, onTrackBet, isLoggedIn, line, setLine, betDirection, setBetDirection }) => {
  if (!data) return null;
  return (
    <div className="mt-8 bg-gray-800 p-6 rounded-lg shadow-xl animate-fade-in">
      <h3 className="text-2xl font-bold text-center mb-6">Projection Result</h3>
      <div className="grid grid-cols-3 gap-4 text-center">
        <div>
          <p className="text-sm text-gray-400">Lower Bound</p>
          <p className="text-2xl font-semibold text-red-400">{data.lower_bound}</p>
        </div>
        <div className="border-l border-r border-gray-700">
          <p className="text-sm text-gray-400">Projected Stat</p>
          <p className="text-4xl font-bold text-green-400">{data.projected_stat}</p>
        </div>
        <div>
          <p className="text-sm text-gray-400">Upper Bound</p>
          <p className="text-2xl font-semibold text-blue-400">{data.upper_bound}</p>
        </div>
      </div>
      <div className="mt-6 border-t border-gray-700 pt-4 text-sm text-gray-300 space-y-2">
        <p><strong>Analysis Breakdown:</strong></p>
        <p>- Recent 10 Game Avg: <span className="font-mono">{data.analysis.recent_avg}</span></p>
        <p>- Last 4 vs Opponent Avg: <span className="font-mono">{data.analysis.vs_opponent_avg}</span></p>
        <p>- Home Avg (Last 10): <span className="font-mono">{data.analysis.home_avg}</span></p>
        <p>- Away Avg (Last 10): <span className="font-mono">{data.analysis.away_avg}</span></p>
        <p>- Games in Analysis Pool: <span className="font-mono">{data.analysis.games_in_pool}</span></p>
      </div>
      {isLoggedIn && (
        <div className="mt-6 space-y-4">
            <div className="flex gap-4 items-end">
              <div className="flex-grow">
                <label className="block text-sm font-medium text-gray-400 mb-2">Betting Line</label>
                <input
                  type="number"
                  value={line}
                  onChange={(e) => setLine(e.target.value)}
                  className="w-full p-3 bg-gray-700 border border-gray-600 rounded-md shadow-sm focus:ring-green-500 focus:border-green-500 transition"
                  placeholder="e.g., 25.5"
                />
              </div>
              <div className="flex rounded-md shadow-sm">
                  <button onClick={() => setBetDirection('OVER')} className={`px-4 py-3 border-gray-600 border rounded-l-md transition ${betDirection === 'OVER' ? 'bg-green-500 text-white' : 'bg-gray-700 hover:bg-gray-600'}`}>
                    Over
                  </button>
                  <button onClick={() => setBetDirection('UNDER')} className={`px-4 py-3 border-gray-600 border rounded-r-md transition ${betDirection === 'UNDER' ? 'bg-red-500 text-white' : 'bg-gray-700 hover:bg-gray-600'}`}>
                    Under
                  </button>
              </div>
            </div>
            <button
              onClick={onTrackBet}
              disabled={!line}
              className="w-full p-3 bg-blue-600 text-white font-bold rounded-md hover:bg-blue-700 disabled:bg-gray-500 disabled:cursor-not-allowed transition shadow-lg"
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
    <div className="fixed inset-0 bg-black bg-opacity-75 flex items-center justify-center z-50">
      <div className="bg-gray-800 p-8 rounded-lg shadow-xl w-full max-w-sm">
        <h2 className="text-2xl font-bold text-center mb-6">{mode === 'signup' ? 'Create Account' : 'Log In'}</h2>
        <form onSubmit={handleSubmit} className="space-y-4">
          <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required className="w-full p-3 bg-gray-700 border border-gray-600 rounded-md" />
          <input type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required className="w-full p-3 bg-gray-700 border border-gray-600 rounded-md" />
          <button type="submit" className="w-full p-3 bg-green-600 font-bold rounded-md hover:bg-green-700 transition">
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

// --- Page Components ---

const ProjectionPage = ({ teams, players, loading, error, setError, isLoggedIn, onBetTracked }) => {
  const [selectedPlayer, setSelectedPlayer] = useState(null);
  const [selectedTeam, setSelectedTeam] = useState(null);
  const [selectedProp, setSelectedProp] = useState('points');
  const [projection, setProjection] = useState(null);
  const [line, setLine] = useState('');
  const [betDirection, setBetDirection] = useState('OVER');

  const handleGetProjection = async () => {
    if (!selectedPlayer || !selectedTeam || !selectedProp) {
      alert('Please select a player, an opponent, and a prop.');
      return;
    }
    try {
      setProjection(null);
      setError(null);
      const response = await api.post('/projections', null, {
        params: {
          player_id: selectedPlayer.id,
          opponent_team_id: selectedTeam.id,
          prop_type: selectedProp,
        },
      });
      setProjection(response.data);
    } catch (err) {
      setError(err.response?.data?.detail || 'An error occurred.');
    }
  };

  const handleTrackBet = async () => {
    if (!selectedPlayer || !selectedProp || !line) return;

    // --- UPDATED: New prop type mapping ---
    const propTypeMap = {
      points: "PTS",
      rebounds: "REB",
      assists: "AST",
      steals: "STL",
      blocks: "BLK",
      fgm: "FGM",
      fga: "FGA",
      "3pm": "3PM",
      "3pa": "3PA",
      turnovers: "TOV",
    };

    const payload = {
      basketball_player_id: selectedPlayer.id,
      basketball_game_id: null,
      prop_type: propTypeMap[selectedProp],
      line: parseFloat(line),
      direction: betDirection,
    };

    try {
      await api.post('/bets', payload);
      alert("Bet successfully tracked!");
      onBetTracked();
      setProjection(null);
      setLine('');
    } catch (error) {
      console.error("Error tracking bet:", error.response?.data || error.message);
      alert("Failed to track bet.");
    }
  };
  
  // --- UPDATED: New prop options ---
  const propOptions = [
      { key: 'points', label: 'Points' },
      { key: 'rebounds', label: 'Rebounds' },
      { key: 'assists', label: 'Assists' },
      { key: 'steals', label: 'Steals' },
      { key: 'blocks', label: 'Blocks' },
      { key: 'fgm', label: 'FGM' },
      { key: 'fga', label: 'FGA' },
      { key: '3pm', label: '3PM' },
      { key: '3pa', label: '3PA' },
      { key: 'turnovers', label: 'Turnovers' },
  ];

  return (
    <main className="bg-gray-800 p-6 rounded-lg shadow-lg">
      <div className="space-y-6">
        <SearchableInput label="Player" options={players} onSelect={setSelectedPlayer} disabled={loading} />
        <SearchableInput label="Opponent" options={teams} onSelect={setSelectedTeam} disabled={loading} />
        <div>
          <label className="block text-sm font-medium text-gray-400 mb-2">Prop Type</label>
           {/* --- UPDATED: New grid layout for more buttons --- */}
          <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
            {propOptions.map((prop) => (
              <button key={prop.key} onClick={() => setSelectedProp(prop.key)} disabled={loading} className={`p-3 rounded-md text-center font-semibold transition text-sm ${selectedProp === prop.key ? 'bg-green-500 text-white shadow-md' : 'bg-gray-700 hover:bg-gray-600'}`}>
                {prop.label}
              </button>
            ))}
          </div>
        </div>
        <button onClick={handleGetProjection} disabled={loading || !selectedPlayer || !selectedTeam} className="w-full p-4 bg-green-600 text-white font-bold rounded-md hover:bg-green-700 disabled:bg-gray-500 disabled:cursor-not-allowed transition shadow-lg">
          {loading ? 'Calculating...' : 'Get Projection'}
        </button>
      </div>
      {error && <p className="text-red-400 text-center mt-4">{error}</p>}
      {projection && <ProjectionDisplay data={projection} onTrackBet={handleTrackBet} isLoggedIn={isLoggedIn} line={line} setLine={setLine} betDirection={betDirection} setBetDirection={setBetDirection} />}
    </main>
  );
};

const BetHistoryPage = ({ refreshKey }) => {
  const [bets, setBets] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchBets = async () => {
      try {
        setLoading(true);
        const response = await api.get('/bets/me');
        setBets(response.data);
      } catch (error) {
        console.error("Failed to fetch bets", error);
      } finally {
        setLoading(false);
      }
    };
    if (localStorage.getItem('authToken')) {
      fetchBets();
    }
  }, [refreshKey]);

  if (loading) return <p>Loading bet history...</p>;

  return (
    <div className="bg-gray-800 p-6 rounded-lg shadow-lg">
      <h2 className="text-2xl font-bold mb-4">Your Tracked Bets</h2>
      {bets.length === 0 ? (
        <p>You haven't tracked any bets yet.</p>
      ) : (
        <ul className="space-y-4">
          {bets.map(bet => (
            <li key={bet.id} className="bg-gray-700 p-4 rounded-md">
              <p className="font-semibold">{bet.player_name} vs {bet.opponent_name}</p>
              <p className="text-lg">{bet.prop_type} {bet.direction} {bet.line}</p>
              <p className="text-sm text-gray-400">Status: {bet.status}</p>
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
        const [teamsResponse, playersResponse] = await Promise.all([
          api.get('/teams'),
          api.get('/players')
        ]);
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
  }

  return (
    <div className="min-h-screen bg-gray-900 text-white p-4 sm:p-8">
      <div className="max-w-2xl mx-auto">
        <header className="text-center mb-10">
          <h1 className="text-4xl sm:text-5xl font-bold text-green-400">Field Day</h1>
          <p className="text-gray-400 mt-2">Player Prop Projection Engine</p>
        </header>

        <nav className="flex justify-between items-center mb-6">
          <div>
            <button onClick={() => setCurrentPage('projections')} className={`px-4 py-2 rounded-md ${currentPage === 'projections' ? 'bg-green-600' : 'bg-gray-700'}`}>Projections</button>
            {token && <button onClick={() => setCurrentPage('history')} className={`ml-2 px-4 py-2 rounded-md ${currentPage === 'history' ? 'bg-green-600' : 'bg-gray-700'}`}>Bet History</button>}
          </div>
          <div>
            {token ? (
              <button onClick={handleLogout} className="bg-red-600 px-4 py-2 rounded-md">Logout</button>
            ) : (
              <>
                <button onClick={() => setAuthMode('login')} className="bg-blue-600 px-4 py-2 rounded-md">Login</button>
                <button onClick={() => setAuthMode('signup')} className="ml-2 bg-gray-700 px-4 py-2 rounded-md">Sign Up</button>
              </>
            )}
          </div>
        </nav>
        
        <AuthModal mode={authMode} setMode={setAuthMode} onLogin={handleLogin} />

        {currentPage === 'projections' && <ProjectionPage teams={teams} players={players} loading={loading} error={error} setError={setError} isLoggedIn={!!token} onBetTracked={handleBetTracked} />}
        {currentPage === 'history' && token && <BetHistoryPage refreshKey={betHistoryRefreshKey} />}

      </div>
    </div>
  );
}

export default App;

