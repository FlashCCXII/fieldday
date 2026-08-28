// src/components/Navbar.jsx
import React, { useState } from "react";
import { LogOut, Menu } from "lucide-react";
import { useAuth } from "../contexts/AuthContext.jsx";
import AuthModal from "./AuthModal.jsx";
import ThemeToggle from "./ThemeToggle.jsx";
import Button from "./ui/Button.jsx";

export default function Navbar({ title, subtitle, onOpenMobileNav }) {
  const [showAuthModal, setShowAuthModal] = useState(false);
  const { isAuthenticated, user, logout } = useAuth();

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-line bg-canvas/85 backdrop-blur">
        <div className="flex items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={onOpenMobileNav}
              aria-label="Open navigation"
              className="rounded-lg p-2 text-muted hover:bg-elevated hover:text-content lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-base font-semibold tracking-tight text-content">
                {title}
              </h1>
              {subtitle ? <p className="truncate text-sm text-muted">{subtitle}</p> : null}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <ThemeToggle />
            {isAuthenticated ? (
              <>
                <span className="hidden max-w-[12rem] truncate text-sm text-muted md:block">
                  {user?.displayName || user?.email}
                </span>
                <Button variant="secondary" size="sm" onClick={logout}>
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="hidden sm:inline">Sign out</span>
                </Button>
              </>
            ) : (
              <Button size="sm" onClick={() => setShowAuthModal(true)}>
                Sign in
              </Button>
            )}
          </div>
        </div>
      </header>

      <AuthModal open={showAuthModal} onClose={() => setShowAuthModal(false)} />
    </>
  );
}
