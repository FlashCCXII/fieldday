// src/pages/AboutPage.jsx - what Field Day is, and what its numbers are (and aren't).
import React from "react";
import { Link, Navigate } from "react-router-dom";

import PageHeader from "../components/layout/PageHeader.jsx";
import { useMyProfile } from "../hooks/useSocial.js";

export default function AboutPage() {
  return (
    <div className="space-y-4">
      <PageHeader title="About Field Day" />
      <div className="type-body max-w-prose space-y-3">
        <p>Field Day projects player and team stats for the NFL, NBA, NHL, MLB, college football and soccer, prices
          any line you give it, and keeps track of your picks. It settles them automatically from the box scores.</p>
        <p>Every projection comes from each player's recent games, adjusted for the opponent, home and away, injuries
          and his role. Past Weeks shows how those projections did against what actually happened.</p>
        <p>Chances are our best guess, not a promise. Hot & Cold, Popular Picks and other people's records show the
          past. They don't predict the future. Bet responsibly. If gambling stops being fun, stop.</p>
        <p><Link to="/past-weeks" className="inline-flex min-h-11 items-center font-semibold text-accent-text hover:underline">See how accurate we&apos;ve been</Link></p>
      </div>
    </div>
  );
}

/** /me -> your public profile, or Settings to pick a username first. */
export function MeRedirect() {
  const me = useMyProfile();
  if (me.isLoading) return <div className="skeleton h-40" />;
  return <Navigate to={me.data?.username ? `/u/${me.data.username}` : "/settings"} replace />;
}
