// src/components/sheet/FormLine.jsx - a Hot & Cold form line (DESIGN.md,
// "Form line"). It reads like a racing form: the player, the market and
// line, "9 of 10", and the last 10 games as marks, oldest first. A filled
// dot is a game over the line and an open one a game under it. The marks
// take the row's temperature (orange hot, blue cold), so a cold streak never
// looks like a run of losses.
import React from "react";
import { Link } from "react-router-dom";
import { Flame, Snowflake } from "lucide-react";

import TeamBadge from "../data/TeamBadge.jsx";
import { marketLabel } from "../../design/icons.js";
import { formMarks } from "../../utils/sheet.js";
import { windowOf } from "../../utils/trends.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

const MARK = { over: "●", under: "○", push: "–" };

export default function FormLine({ t, n = 10, className }) {
  const w = windowOf(t, n);
  const hot = w.hot;
  const side = hot ? "OVER" : "UNDER";
  const hits = hot ? w.overs : w.unders;
  const marks = formMarks(t.values, t.line, n);
  const Icon = hot ? Flame : Snowflake;
  const ourSide = t.projection == null ? null : t.projection > t.line ? "OVER" : "UNDER";
  const rolesOff = t.context?.clean === false
    ? Math.min(t.context.current_team_games ?? t.games, t.context.current_role_games ?? t.games) : null;
  return (
    <li className={className}>
      <Link to={`/players/${t.league}/${encodeURIComponent(t.player_id)}?market=${encodeURIComponent(t.market)}`}
            className="block min-h-12 space-y-0.5 py-2.5 pr-1 hover:bg-elevated">
        <span className="flex items-baseline justify-between gap-3">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="type-row truncate">{t.player_name}</span>
            <TeamBadge brand={t.team_color ? { abbr: t.team_abbr, color: t.team_color } : null} abbr={t.team_abbr} size="xs" />
          </span>
          <span className="type-figure whitespace-nowrap text-content">{COPY.sheet.record(hits, w.games)}</span>
        </span>
        <span className="type-table block truncate">{COPY.sheet.formMarket(marketLabel(t.market), t.line)}</span>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className={cn("inline-flex items-center gap-1 text-xs font-bold", hot ? "text-hot" : "text-cold")}>
            <Icon className="h-3.5 w-3.5" strokeWidth={2.25} aria-hidden="true" />
            {hot ? COPY.hotCold.hot : COPY.hotCold.cold}
          </span>
          <span role="img" aria-label={COPY.sheet.formLabel(side, hits, w.games)}
                className={cn("font-mono text-[0.9375rem] leading-none tracking-[0.12em]", hot ? "text-hot" : "text-cold")}>
            {marks.map((m) => MARK[m]).join("")}
          </span>
          {ourSide ? (
            <span className="type-agate">{COPY.sheet.ourSide(ourSide, ourSide === side ? t.p_side : null)}</span>
          ) : null}
        </span>
        {/* A new team or role makes the old games a weaker guide: say so. */}
        {rolesOff != null ? <span className="type-agate block">{COPY.hotCold.role(rolesOff, t.games)}</span> : null}
      </Link>
    </li>
  );
}
