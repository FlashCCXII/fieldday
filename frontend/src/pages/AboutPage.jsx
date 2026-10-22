// src/pages/AboutPage.jsx - what Field Day is, and what its numbers are (and aren't).
import React from "react";
import { Link, Navigate } from "react-router-dom";

import Card from "../components/ui/Card.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { useMyProfile } from "../hooks/useSocial.js";

export default function AboutPage() {
  return (
    <div className="space-y-4">
      <PageHeader title="About Field Day" />
      <Card className="space-y-3 p-5 text-sm text-muted">
        <p>Field Day projects player and team stats for the NFL, NBA, NHL, MLB, college football and soccer, prices
          any line you give it, and keeps track of your picks - settling them automatically from the box scores.</p>
        <p>Every projection comes from each player's recent games, adjusted for the opponent, home and away, injuries
          and his role. Past weeks shows how those projections did against what actually happened.</p>
        <p>Probabilities are estimates, not guarantees. Trends, popular picks and other people's records describe the
          past; they don't predict the future. Bet responsibly - if gambling stops being fun, stop.</p>
        <p><Link to="/past-weeks" className="font-semibold text-accent-text hover:underline">See how accurate we've been</Link></p>
      </Card>
    </div>
  );
}

/** /me -> your public profile, or Settings to pick a username first. */
export function MeRedirect() {
  const me = useMyProfile();
  if (me.isLoading) return <div className="skeleton h-40 rounded-card" />;
  return <Navigate to={me.data?.username ? `/u/${me.data.username}` : "/settings"} replace />;
}
