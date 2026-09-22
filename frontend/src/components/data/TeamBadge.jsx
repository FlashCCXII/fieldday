// src/components/data/TeamBadge.jsx
//
// A team, drawn. docs/DESIGN-SYSTEM.md, "Imagery".
//
// By default this is ORIGINAL artwork: the abbreviation in the team's own
// colours, with a secondary-colour keyline. The real logo is shown only when
// the API sends `logo_url`, which it does only when SHOW_TEAM_LOGOS is on (see
// backend/core/branding.py). The component doesn't know the policy and
// shouldn't: it draws what it's given, and falls back to the badge if the
// image fails to load.

import React, { useState } from "react";
import { cn } from "../../utils/cn.js";
import { readableOn } from "../../utils/color.js";

const SIZES = {
  xs: { box: "h-5 w-5 rounded", text: "text-[0.5625rem]" },
  sm: { box: "h-7 w-7 rounded-md", text: "text-[0.6875rem]" },
  md: { box: "h-9 w-9 rounded-lg", text: "text-sm" },
  lg: { box: "h-14 w-14 rounded-xl", text: "text-xl" },
};

export default function TeamBadge({ brand, abbr, size = "sm", className }) {
  const [failed, setFailed] = useState(false);
  const code = (brand?.abbr || abbr || "").toUpperCase();
  const color = brand?.color || null;
  const keyline = brand?.color2 || null;
  const s = SIZES[size] || SIZES.sm;

  if (brand?.logo_url && !failed) {
    return (
      <img
        src={brand.logo_url}
        alt={code}
        loading="lazy"
        onError={() => setFailed(true)}
        className={cn(s.box, "shrink-0 bg-elevated object-contain p-0.5", className)}
      />
    );
  }

  return (
    <span
      role="img"
      aria-label={code || "Team"}
      className={cn(
        s.box,
        "inline-flex shrink-0 items-center justify-center font-display font-bold leading-none tracking-tight",
        // No colour on record: a neutral chip rather than a guessed colour.
        !color && "border border-line bg-elevated text-muted",
        s.text,
        className
      )}
      style={
        color
          ? {
              backgroundColor: color,
              color: readableOn(color),
              boxShadow: keyline ? `inset 0 0 0 2px ${keyline}` : undefined,
            }
          : undefined
      }
    >
      {code.slice(0, 3)}
    </span>
  );
}
