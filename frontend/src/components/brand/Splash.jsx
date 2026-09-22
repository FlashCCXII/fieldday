// src/components/brand/Splash.jsx
//
// The loading screen while the session resolves. It matches the pre-JS splash
// in index.html (same mark, same place), so the hand-off from HTML to React
// doesn't jump.

import React from "react";
import { LogoMark, Wordmark } from "./Logo.jsx";

export default function Splash({ label = "Loading Field Day" }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-canvas" role="status" aria-label={label}>
      <LogoMark size={56} className="animate-pulse" />
      <Wordmark size="md" />
    </div>
  );
}
