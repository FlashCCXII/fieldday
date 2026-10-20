// src/components/brand/Logo.jsx
//
// The Field Day mark and wordmark. docs/DESIGN-SYSTEM.md, "Logo".
//
// The mark is an F built from a flagpole and two pennants - a school field
// day's bunting, and a letter. The same geometry lives in
// public/brand/mark.svg (favicon and app icons are generated from that file by
// `npm run icons`); keep the two in step.
//
// Usage rules:
//   * The mark's own colours are fixed (brand-bright, white, blush). Don't
//     recolour it to match a surface; put it on canvas, surface or ink.
//   * Minimum size 16px for the mark, 20px cap-height for the wordmark.
//   * The wordmark is always Barlow Condensed 700 italic, uppercase.

import React from "react";
import { cn } from "../../utils/cn.js";

export function LogoMark({ size = 28, className, title = "Field Day" }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role="img"
      aria-label={title}
      className={cn("shrink-0", className)}
    >
      <rect width="32" height="32" rx="8" fill="#FF3D8B" />
      <rect x="7" y="6" width="3.2" height="20.5" rx="1.6" fill="#FFFFFF" />
      <path d="M11 6.2 26 10.2 11 14.2Z" fill="#FFFFFF" />
      <path d="M11 16.2 20.5 18.7 11 21.2Z" fill="#FFE3EE" />
    </svg>
  );
}

export function Wordmark({ size = "md", showTagline = true, className }) {
  const text = { sm: "text-lg", md: "text-[1.375rem]", lg: "text-4xl" }[size];
  return (
    <span className={cn("inline-flex flex-col leading-none", className)}>
      <span className={cn("font-display font-bold italic uppercase tracking-wide text-content", text)}>
        Field Day
      </span>
      {showTagline ? (
        <span className="mt-0.5 text-[0.5625rem] font-semibold uppercase tracking-[0.32em] text-subtle">
          Plays
        </span>
      ) : null}
    </span>
  );
}

/** Mark + wordmark, the standard lockup. */
export default function Logo({ size = "md", showTagline = true, className }) {
  const mark = { sm: 24, md: 30, lg: 56 }[size];
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark size={mark} />
      <Wordmark size={size} showTagline={showTagline} />
    </span>
  );
}
