// src/components/brand/SportIcon.jsx
//
// NFL and NBA glyphs. Lucide (the app's icon set) has neither an American
// football nor a basketball, so these are drawn to Lucide's grid and stroke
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

// League ids and legacy bet sport values -> sport. Keyed explicitly: this used
// to be `isNba ? basketball : football`, which would have drawn a football for
// every league that isn't the NBA - MLB and the Premier League included.
const SPORT_OF = {
  nfl: "football", cfb: "football", football: "football",
  nba: "basketball", basketball: "basketball",
  mlb: "baseball", baseball: "baseball",
  epl: "soccer", ucl: "soccer", soccer: "soccer",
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
  return <GenericIcon title={props.title ?? ""} {...props} />;
}
