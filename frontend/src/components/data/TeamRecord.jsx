// src/components/data/TeamRecord.jsx
//
// A team's season record ("3-1", "3-1-1"), regular season so far - or, for an
// NBA playoff game, the series ("(3-1)"). Sent on every matchup as
// home_record / away_record (backend core/records.py).
// Renders nothing when there's no record yet.

import React from "react";
import { cn } from "../../utils/cn.js";

export default function TeamRecord({ record, className }) {
  if (!record) return null;
  return <span className={cn("tnum shrink-0 text-2xs font-normal text-subtle", className)}>{record}</span>;
}
