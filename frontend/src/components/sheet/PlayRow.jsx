// src/components/sheet/PlayRow.jsx - the play row (DESIGN.md, "Play row").
//
// The core part: every page that lists picks uses it, so a pick looks and
// behaves the same everywhere.
//
//   [no.] Player                               projected   chance
//         [TEAM] Over 4.5 rebounds, vs OPP
//
// The pick is written out ("Over 4.5 rebounds", in pen green or red) under
// the name; the right-hand columns are our projection and the chance.
// A top play ("marked") gets the highlighter across its main line (number,
// name, figures), the way a pen marks a line of print, plus bold figures and
// the deep-blue number, and announces "Top play", so the yellow never carries
// the meaning alone. The pick line underneath stays on paper. Tapping the row opens it in place: why,
// whose line it is, any caution, and Add to slip.

import React, { useId, useState } from "react";
import { Link } from "react-router-dom";

import Button from "../ui/Button.jsx";
import TeamBadge from "../data/TeamBadge.jsx";
import AvailabilityTag from "../data/AvailabilityTag.jsx";
import LineGapNotice from "../data/LineGapNotice.jsx";
import { selectionKey, useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { DIRECTION_CLASSES, marketLabel } from "../../design/icons.js";
import { bookName } from "../../utils/books.js";
import { pickSd } from "../../utils/lineGap.js";
import { selectionFromPick } from "../../utils/quickAdd.js";
import { tone } from "../../utils/availability.js";
import { chanceText, dayWord, lineText, marketWord, opponentText, oursText } from "../../utils/sheet.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

const C = COPY.sheet;
// Fixed widths so the figures line up down the list and under the heads.
const NUMS = "grid shrink-0 grid-cols-[4.5rem_3rem] gap-x-2 text-right sm:grid-cols-[5.5rem_4rem]";

/** The column heads over a list of play rows. */
export function PlayHeads({ className }) {
  return (
    <div className={cn("flex justify-end py-1.5 pr-1", className)} aria-hidden="true">
      <span className={cn(NUMS, "type-agate")}>
        <span>{C.columns.projected}</span><span>{C.columns.chance}</span>
      </span>
    </div>
  );
}

function Expanded({ pick, id, extra }) {
  const slip = useBetSlip();
  const selection = selectionFromPick(pick);
  const onSlip = slip.has(selectionKey(selection));
  const market = marketLabel(pick.prop).toLowerCase();
  const ours = oursText(pick.projected);
  const add = () => {
    if (onSlip) return;
    slip.add(selection);
    navigator.vibrate?.(10);
  };
  return (
    <div id={id} className="animate-fade-in space-y-2 pb-3 pl-8 pr-1">
      <p className="type-body text-sm">
        {pick.recent_avg != null ? C.why(pick.recent_avg, ours, `${pick.line} ${market}`) : C.whyNoAvg(ours, `${pick.line} ${market}`)}
      </p>
      <p className="type-agate">{pick.line_book ? C.bookLine(bookName(pick.line_book)) : C.ourLine}</p>
      {pick.line_book ? <LineGapNotice projected={pick.projected} postedLine={pick.line} sd={pickSd(pick)} compact /> : null}
      {extra}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-1">
        <Button size="sm" onClick={add} disabled={onSlip} aria-pressed={onSlip}>{onSlip ? C.onSlip : C.addToSlip}</Button>
        <Link to={`/matchups/${pick.league}/${pick.game_id}?player=${encodeURIComponent(pick.player_id)}&prop=${encodeURIComponent(pick.prop)}`}
              className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
          {C.openGame}
        </Link>
      </div>
    </div>
  );
}

export default function PlayRow({ pick, rank, marked = false, index = 0, extra, now }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const market = marketLabel(pick.prop);
  const side = pick.direction === "UNDER" ? "Under" : "Over";
  const day = dayWord(pick.game_date, now);
  const where = [opponentText(pick.matchup, pick.team_abbr, pick.is_home), day].filter(Boolean).join(", ");
  return (
    <li>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        aria-label={`${marked ? `${C.topPlay}. ` : ""}${C.rowLabel(pick.player_name, market, `${side} ${pick.line}`, pick.probability)}`}
        className={cn("block min-h-12 w-full py-2 pr-1 text-left", !marked && "hover:bg-elevated")}
      >
        <span className={cn("relative flex items-center gap-2 py-1", marked && "on-hl")}>
          {marked ? <span className="hl-band hl-sweep" style={{ "--d": `${Math.min(index, 7) * 120}ms` }} aria-hidden="true" /> : null}
          <span className="relative w-6 shrink-0 font-mono text-[0.8125rem] font-semibold text-accent-text">{rank}</span>
          <span className="type-row relative min-w-0 flex-1 truncate">{pick.player_name}</span>
          <span className={cn(NUMS, "relative font-mono text-sm tnum")}>
            <span className={marked ? "font-semibold text-content" : "text-muted"}>{oursText(pick.projected)}</span>
            <span className={cn("text-content", marked ? "font-bold" : "font-semibold")}>{chanceText(pick.probability)}</span>
          </span>
        </span>
        <span className="mt-1 flex min-w-0 items-center gap-1.5 pl-8">
          <TeamBadge brand={pick.team_color ? { abbr: pick.team_abbr, color: pick.team_color } : null}
                     abbr={pick.team_abbr} size="xs" />
          <span className="type-table truncate">
            <span className={cn(DIRECTION_CLASSES[pick.direction]?.text ?? "text-over", "font-semibold")}>
              {lineText(pick.direction, pick.line)}
            </span>{" "}
            <span className="text-content">{marketWord(market)}</span>
            {where ? `, ${where}` : ""}
          </span>
        </span>
        {/* Its own line, so a long status never squeezes the name. */}
        {pick.status ? (
          <span className="mt-0.5 block pl-8"><AvailabilityTag status={pick.status} waiting={tone(pick.status) === "uncertain"} /></span>
        ) : null}
      </button>
      {open ? <Expanded pick={pick} id={id} extra={extra} /> : null}
    </li>
  );
}
