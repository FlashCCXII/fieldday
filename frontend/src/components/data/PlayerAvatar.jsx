// src/components/data/PlayerAvatar.jsx
//
// A player, drawn. docs/DESIGN-SYSTEM.md, "Imagery".
//
// Default: initials on a tint of the team colour, ringed in that colour -
// original artwork that still tells you the team at a glance. A headshot is
// shown only when the API sends `headshotUrl`, which it does only when
// SHOW_PLAYER_HEADSHOTS is on (player photos are copyrighted, and likeness is
// group-licensed by the players' unions). Falls back to initials on error.

import React, { useState } from "react";
import { cn } from "../../utils/cn.js";
import { withAlpha } from "../../utils/color.js";
import { initials } from "../../utils/names.js";

const SIZES = {
  xs: "h-6 w-6 text-[0.5625rem]",
  sm: "h-8 w-8 text-[0.6875rem]",
  md: "h-10 w-10 text-xs",
  lg: "h-14 w-14 text-base",
};


export default function PlayerAvatar({ name, headshotUrl, teamColor, size = "sm", className }) {
  const [failed, setFailed] = useState(false);
  const ring = teamColor ? { boxShadow: `0 0 0 2px ${teamColor}` } : undefined;
  const box = cn(
    "relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full",
    SIZES[size] || SIZES.sm,
    !teamColor && "ring-1 ring-line",
    className
  );

  if (headshotUrl && !failed) {
    return (
      <span className={cn(box, "bg-elevated")} style={ring}>
        <img
          src={headshotUrl}
          alt={name || ""}
          loading="lazy"
          onError={() => setFailed(true)}
          className="h-full w-full object-cover object-top"
        />
      </span>
    );
  }

  return (
    <span
      role="img"
      aria-label={name || "Player"}
      className={cn(box, "bg-elevated font-semibold text-content")}
      style={{ ...ring, ...(teamColor ? { backgroundColor: withAlpha(teamColor, 0.22) } : {}) }}
    >
      {initials(name)}
    </span>
  );
}
