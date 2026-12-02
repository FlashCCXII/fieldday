// src/components/brand/Logo.jsx
//
// The Field Day mark and wordmark (DESIGN.md, "Color" and "Masthead").
//
// The mark is an F built from a flagpole and two pennants: a school field
// day's bunting, and a letter. It prints in one colour, Ink, like a sheet's
// masthead, and inverts with the mode (Paper pennants on an Ink tile by day,
// the reverse at night). `variant="highlight"` puts the top pennant in
// highlighter yellow: an option on offer, not yet chosen.
//
// public/brand/mark.svg (favicon and app icons, `npm run icons`) still has the
// old magenta mark until a variant is chosen. Keep the two in step after that.
//
// Minimum size 16px for the mark.

import React from "react";
import { cn } from "../../utils/cn.js";

export function LogoMark({ size = 28, variant = "ink", className, title = "Field Day" }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" role="img" aria-label={title} className={cn("shrink-0", className)}>
      <rect width="32" height="32" rx="4" fill="rgb(var(--fd-content))" />
      <rect x="7" y="6" width="3.2" height="20.5" rx="0.8" fill="rgb(var(--fd-canvas))" />
      <path d="M11 6.2 26 10.2 11 14.2Z" fill={variant === "highlight" ? "rgb(var(--fd-highlight))" : "rgb(var(--fd-canvas))"} />
      <path d="M11 16.2 20.5 18.7 11 21.2Z" fill="rgb(var(--fd-canvas))" />
    </svg>
  );
}

export function Wordmark({ size = "md", className }) {
  const text = { sm: "text-[1.0625rem]", md: "text-xl", lg: "text-4xl" }[size];
  return (
    <span className={cn("font-sans font-black leading-none tracking-[-0.01em] text-content wdth-125", text, className)}>
      Field Day
    </span>
  );
}

/** Mark + wordmark, the standard lockup. */
export default function Logo({ size = "md", variant = "ink", className }) {
  const mark = { sm: 22, md: 26, lg: 48 }[size];
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <LogoMark size={mark} variant={variant} />
      <Wordmark size={size} />
    </span>
  );
}
