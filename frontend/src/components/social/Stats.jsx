// src/components/social/Stats.jsx - a profile's numbers (definitions: backend core/social.py).
import React from "react";

function Stat({ label, value, sub }) {
  return (
    <div className="border-t-[3px] border-line pt-2">
      <p className="type-agate">{label}</p>
      <p className="type-stat-md text-content">{value}</p>
      {sub ? <p className="type-agate">{sub}</p> : null}
    </div>
  );
}

const pct = (v) => (v == null ? "—" : `${v}%`);
const rec = (s) => `${s.won}-${s.lost}${s.push ? `-${s.push}` : ""}`;

export default function Stats({ stats }) {
  if (!stats) return null;
  const st = stats.streak;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      <Stat label="Win rate" value={pct(stats.all_time.win_rate)} sub={rec(stats.all_time)} />
      <Stat label="This week" value={pct(stats.this_week.win_rate)} sub={rec(stats.this_week)} />
      <Stat label="Streak" value={st.length ? `${st.kind}${st.length}` : "—"} sub={st.kind === "W" ? "winning" : st.kind === "L" ? "losing" : null} />
      <Stat label="Slips" value={stats.all_time.won + stats.all_time.lost + stats.all_time.push} sub="settled" />
    </div>
  );
}
