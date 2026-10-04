// src/components/social/UserAvatar.jsx
//
// A user's profile picture, or - if they haven't set one, or it fails to
// load - their initial on a colour derived from the username, so a list of
// people never shows broken images or identical grey circles.

import React, { useState } from "react";
import { API_BASE } from "../../services/api.js";
import { cn } from "../../utils/cn.js";

const SIZES = { sm: "h-8 w-8 text-xs", md: "h-10 w-10 text-sm", lg: "h-16 w-16 text-xl", xl: "h-20 w-20 text-2xl" };

function hue(name) {
  let h = 0;
  for (const ch of name || "") h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}

export default function UserAvatar({ username, url, size = "md", className }) {
  const [failed, setFailed] = useState(false);
  const box = cn("inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full", SIZES[size], className);
  if (url && !failed) {
    return <img src={`${API_BASE}${url}`} alt="" className={cn(box, "object-cover")} onError={() => setFailed(true)} />;
  }
  return (
    <span className={cn(box, "font-semibold uppercase text-white")} style={{ background: `hsl(${hue(username)} 45% 42%)` }}
          aria-hidden="true">
      {(username || "?").slice(0, 1)}
    </span>
  );
}
