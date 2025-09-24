// src/components/Sidebar.jsx
import React from "react";
import { Link, useLocation } from "react-router-dom";

const Sidebar = ({ league, setLeague, isAuthenticated, user }) => {
  const location = useLocation();

  const navButtonClasses = (path) =>
    `flex items-center gap-3 px-4 py-2 rounded-lg transition ${
      location.pathname === path ? "bg-indigo-600 text-white" : "text-gray-400 hover:bg-gray-800 hover:text-white"
    }`;

  return (
    <aside className="w-64 bg-gray-900 p-6 border-r border-gray-800 min-h-screen flex flex-col justify-between">
      <div>
        <h1 className="text-2xl font-bold text-indigo-400 mb-10">Field Day</h1>
        <nav className="space-y-2">
          {/* League Switch */}
          <button
            onClick={() => setLeague("nba")}
            className={`flex items-center gap-3 px-4 py-2 rounded-lg ${
              league === "nba" ? "bg-indigo-600 text-white" : "text-gray-400 hover:bg-gray-800 hover:text-white"
            }`}
          >
            🏀 NBA
          </button>
          <button
            onClick={() => setLeague("nfl")}
            className={`flex items-center gap-3 px-4 py-2 rounded-lg ${
              league === "nfl" ? "bg-indigo-600 text-white" : "text-gray-400 hover:bg-gray-800 hover:text-white"
            }`}
          >
            🏈 NFL
          </button>

          {/* Page Links */}
          <Link to="/" className={navButtonClasses("/")}>
            📊 Projections
          </Link>
          {isAuthenticated && (
            <>
              <Link to="/history" className={navButtonClasses("/history")}>
                📝 Bet History
              </Link>
              <Link to="/settings" className={navButtonClasses("/settings")}>
                ⚙️ Settings
              </Link>
            </>
          )}
        </nav>
      </div>

      {isAuthenticated && user && (
        <div className="text-sm text-gray-400">
          <p className="truncate">{user.displayName || user.email}</p>
        </div>
      )}
    </aside>
  );
};

export default Sidebar;
