// src/components/Navbar.jsx
import React, { useState } from "react";
import { useAuth } from "../hooks/useAuth";
import AuthModal from "./AuthModal";

const Navbar = ({ isAuthenticated, user }) => {
  const [showAuthModal, setShowAuthModal] = useState(false);
  const { logout } = useAuth();

  const handleAuthSuccess = (user) => {
    setShowAuthModal(false);
    // Auth state is automatically managed by useAuth hook
  };

  const handleLogout = async () => {
    try {
      await logout();
    } catch (error) {
      console.error("Logout failed:", error);
    }
  };

  return (
    <>
      <header className="flex justify-between items-center mb-10">
        <div>
          <h2 className="text-3xl font-bold">Projections</h2>
          <p className="text-gray-400">Player & Team Prop Projection Engine</p>
        </div>
        <div className="flex items-center gap-4">
          {!isAuthenticated ? (
            <>
              <button
                onClick={() => setShowAuthModal(true)}
                className="bg-indigo-600 px-4 py-2 rounded-lg font-semibold hover:bg-indigo-700 transition"
              >
                Sign In
              </button>
            </>
          ) : (
            <div className="flex items-center gap-4">
              <div className="text-right">
                <p className="text-sm text-gray-400">Welcome back</p>
                <p className="font-semibold">{user?.displayName || user?.email}</p>
              </div>
              <button
                onClick={handleLogout}
                className="bg-gray-700 px-4 py-2 rounded-lg font-semibold hover:bg-gray-600 transition"
              >
                Sign Out
              </button>
            </div>
          )}
        </div>
      </header>
      
      <AuthModal 
        show={showAuthModal} 
        onClose={() => setShowAuthModal(false)} 
        onAuthSuccess={handleAuthSuccess} 
      />
    </>
  );
};

export default Navbar;
