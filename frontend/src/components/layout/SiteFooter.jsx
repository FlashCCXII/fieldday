// src/components/layout/SiteFooter.jsx - on every page (launch step 6): the
// legal links, the "not a sportsbook" notice, the age rule and the helpline.
import React from "react";
import { Link } from "react-router-dom";

import { HELPLINE, SITE, SUPPORT_EMAIL } from "../../config/legal.js";
import { MIN_AGE } from "../../config/age.js";

const LINKS = [["/terms", "Terms"], ["/privacy", "Privacy"], ["/responsible-gaming", "Responsible gaming"], ["/about", "About"]];

export default function SiteFooter() {
  return (
    <footer className="mt-10 space-y-2 border-t border-line pt-4 text-xs text-subtle">
      <nav aria-label="Footer" className="flex flex-wrap gap-x-4 gap-y-1">
        {LINKS.map(([to, label]) => <Link key={to} to={to} className="hover:text-content hover:underline">{label}</Link>)}
        <a href={`mailto:${SUPPORT_EMAIL}`} className="hover:text-content hover:underline">Contact</a>
      </nav>
      <p>
        {SITE} is a sports analytics site, not a sportsbook: it accepts no wagers and offers no prizes. Projections are
        estimates, not guarantees. Accounts are {MIN_AGE}+. Gambling problem? Call or text{" "}
        <a href={HELPLINE.tel} className="font-semibold hover:underline">{HELPLINE.name}</a>.
      </p>
      {/* Data credits. football-data.org's terms (s.7) REQUIRE this exact
          sentence; nflverse's CC BY 4.0 licence requires credit; CFBD and
          The Odds API ask for it. */}
      <p>
        Football data provided by the Football-Data.org API. NFL data from nflverse (CC BY 4.0). College football
        data provided by CollegeFootballData.com. Odds from The Odds API.
      </p>
    </footer>
  );
}
