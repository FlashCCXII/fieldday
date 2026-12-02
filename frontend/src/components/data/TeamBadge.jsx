// src/components/data/TeamBadge.jsx
//
// A team, drawn: the abbreviation on the team's own colour, with its second
// colour as a keyline (DESIGN.md, "Color"). utils/color.badgeColors keeps the
// text at 4.5:1 or better, darkening a mid colour slightly when it must.
//
// The real logo is shown only when the API sends `logo_url`, which it does
// only when SHOW_TEAM_LOGOS is on (backend/core/branding.py). The component
// draws what it's given, and falls back to the badge if the image fails.

import React, { useState } from "react";
import { cn } from "../../utils/cn.js";
import { badgeColors } from "../../utils/color.js";

const SIZES = {
  xs: { box: "h-[1.125rem] min-w-[1.75rem] px-1", text: "text-[0.625rem]", keyline: 1 },
  sm: { box: "h-6 min-w-[2.125rem] px-1", text: "text-[0.6875rem]", keyline: 1.5 },
  md: { box: "h-9 w-9", text: "text-sm", keyline: 2 },
  lg: { box: "h-14 w-14", text: "text-xl", keyline: 2.5 },
};

export default function TeamBadge({ brand, abbr, size = "sm", className }) {
  const [failed, setFailed] = useState(false);
  const code = (brand?.abbr || abbr || "").toUpperCase();
  const colors = badgeColors(brand?.color);
  const keyline = brand?.color2 && brand.color2.toUpperCase() !== colors?.fill ? brand.color2 : null;
  const s = SIZES[size] || SIZES.sm;

  if (brand?.logo_url && !failed) {
    return (
      <img
        src={brand.logo_url}
        alt={code}
        loading="lazy"
        onError={() => setFailed(true)}
        className={cn(s.box, "shrink-0 rounded-sm bg-elevated object-contain p-0.5", className)}
      />
    );
  }

  // Nothing to print (an FCS team with no abbreviation): no empty box.
  if (!code) return null;

  const shadows = [
    keyline ? `inset 0 0 0 ${s.keyline}px ${keyline}` : null,
    colors?.edge ? "0 0 0 1px rgb(var(--fd-line))" : null,
  ].filter(Boolean);

  return (
    <span
      role="img"
      aria-label={code || "Team"}
      className={cn(
        s.box,
        "inline-flex shrink-0 items-center justify-center rounded-[3px] font-sans font-extrabold leading-none wdth-90",
        // No colour on record: a plain ink-outlined chip, never a guessed colour.
        !colors && "border border-line bg-surface text-muted",
        s.text,
        className
      )}
      style={colors ? { backgroundColor: colors.fill, color: colors.text, boxShadow: shadows.join(", ") || undefined } : undefined}
    >
      {code.slice(0, 4)}
    </span>
  );
}
