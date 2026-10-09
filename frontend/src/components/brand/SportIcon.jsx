// src/components/brand/SportIcon.jsx
//
// Sport glyphs. Lucide (the app's icon set) has no sport balls, so these are drawn to Lucide's grid and stroke
// rules - 24x24, 2px round-capped strokes, currentColor - so they sit beside
// Lucide icons without looking borrowed. Generic ball shapes, not league marks.

import React from "react";

function Base({ size = 16, className, title, children }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : "true"}
    >
      {children}
    </svg>
  );
}

export function FootballIcon(props) {
  return (
    <Base {...props}>
      <path d="M4.6 19.4C2.4 17.2 2.9 11 6.9 6.9 11 2.9 17.2 2.4 19.4 4.6c2.2 2.2 1.7 8.4-2.3 12.5-4.1 4-10.3 4.5-12.5 2.3Z" />
      <path d="m9.5 14.5 5-5" />
      <path d="m10.5 11.5 2 2" />
      <path d="m12.5 9.5 2 2" />
      <path d="m15.5 4.9 3.6 3.6" />
      <path d="m4.9 15.5 3.6 3.6" />
    </Base>
  );
}

export function BasketballIcon(props) {
  return (
    <Base {...props}>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3v18" />
      <path d="M5.6 5.6c3 2.3 3 10.5 0 12.8" />
      <path d="M18.4 5.6c-3 2.3-3 10.5 0 12.8" />
    </Base>
  );
}

/** A hockey stick and a puck - the shape people read as "hockey". */
export function HockeyIcon(props) {
  return (
    <Base {...props}>
      <path d="M15 3 9.5 16" />
      <path d="M9.5 16c-.5 1.3-1.6 2-3 2H3.5v-2.5" />
      <ellipse cx="17.5" cy="18" rx="3" ry="1.5" />
    </Base>
  );
}

export function BaseballIcon(props) {
  return (
    <Base {...props}>
      <circle cx="12" cy="12" r="9" />
      <path d="M6.3 5.1c2 2 2.6 4.4 2.6 6.9s-.6 4.9-2.6 6.9" />
      <path d="M17.7 5.1c-2 2-2.6 4.4-2.6 6.9s.6 4.9 2.6 6.9" />
    </Base>
  );
}

export function SoccerIcon(props) {
  return (
    <Base {...props}>
      <circle cx="12" cy="12" r="9" />
      <path d="m12 7.5 4 2.9-1.5 4.7h-5L8 10.4Z" />
      <path d="M12 7.5V3.2M16 10.4l4.1-1.3M14.5 15.1l2.5 3.5M9.5 15.1 7 18.6M8 10.4 3.9 9.1" />
    </Base>
  );
}

// League ids and legacy bet sport values -> sport. Keyed explicitly: this used
// to be `isNba ? basketball : football`, which would have drawn a football for
// every league that isn't the NBA - MLB and the Premier League included.
const SPORT_OF = {
  nfl: "football", cfb: "football", football: "football",
  nba: "basketball", wnba: "basketball", basketball: "basketball",
  mlb: "baseball", baseball: "baseball",
  nhl: "hockey", hockey: "hockey",
  epl: "soccer", ucl: "soccer", laliga: "soccer", bundesliga: "soccer", seriea: "soccer", ligue1: "soccer",
  worldcup: "soccer", euro: "soccer", soccer: "soccer",
};

/** A neutral mark for a sport without its own glyph yet. */
function GenericIcon(props) {
  return (
    <Base {...props}>
      <circle cx="12" cy="12" r="8" />
    </Base>
  );
}

/** The glyph for a sport ("football"), a league id ("nfl") or a bet's sport enum. */
export default function SportIcon({ sport, league, ...props }) {
  const kind = SPORT_OF[String(sport || league || "").toLowerCase()];
  if (kind === "basketball") return <BasketballIcon title={props.title ?? "Basketball"} {...props} />;
  if (kind === "football") return <FootballIcon title={props.title ?? "Football"} {...props} />;
  if (kind === "hockey") return <HockeyIcon title={props.title ?? "Hockey"} {...props} />;
  if (kind === "baseball") return <BaseballIcon title={props.title ?? "Baseball"} {...props} />;
  if (kind === "soccer") return <SoccerIcon title={props.title ?? "Soccer"} {...props} />;
  return <GenericIcon title={props.title ?? ""} {...props} />;
}
