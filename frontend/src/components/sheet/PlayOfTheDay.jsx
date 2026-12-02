// src/components/sheet/PlayOfTheDay.jsx - Play of the Day, its own card at the
// top of Home (DESIGN.md, "Play of the day").
//
// The one boxed thing on the sheet: an Ink-ruled card with the player marked
// in highlighter (it's the top play of the day), the pick written out, the
// chance in big figures, and Add to slip. How it's picked and the past record
// (the proof it isn't cherry-picked) sit one tap away. Picked by rule on the
// server (backend hub/play_of_day.py) and frozen once shown. Worded as a
// featured pick, never "lock" or advice.
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Check, X } from "lucide-react";

import Button from "../ui/Button.jsx";
import Modal from "../ui/Modal.jsx";
import TeamBadge from "../data/TeamBadge.jsx";
import AvailabilityTag from "../data/AvailabilityTag.jsx";
import { selectionKey, useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { DIRECTION_CLASSES, marketLabel } from "../../design/icons.js";
import { bookName } from "../../utils/books.js";
import { selectionFromPick } from "../../utils/quickAdd.js";
import { chanceText, dayWord, lineText, marketWord, opponentText, oursText } from "../../utils/sheet.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

const P = COPY.potd;

function HowItsPicked({ open, onClose, record }) {
  return (
    <Modal open={open} onClose={onClose} title={P.how}>
      <ul className="list-disc space-y-1.5 pl-5 text-[0.9375rem] text-content">
        {P.rules.map((r) => <li key={r}>{r}</li>)}
      </ul>
      <p className="mt-4 text-[0.9375rem] text-content">
        {record?.n ? <span className="font-semibold">{P.past(record.hits, record.n)} </span> : `${P.none} `}
        <Link to="/play-of-the-day" onClick={onClose} className="font-semibold text-accent-text hover:underline">{P.seeEvery}</Link>
      </p>
      {record?.n && record.n < 30 ? <p className="type-agate mt-1">{P.small}</p> : null}
      <p className="type-agate mt-4">{P.notAdvice}</p>
    </Modal>
  );
}

/** `pick` is the play in the play row's shape; `play` the raw one (outcome, availability). */
export default function PlayOfTheDay({ pick, play, record, now }) {
  const slip = useBetSlip();
  const [info, setInfo] = useState(false);
  const selection = selectionFromPick(pick);
  const onSlip = slip.has(selectionKey(selection));
  const where = [opponentText(pick.matchup, pick.team_abbr, pick.is_home), dayWord(pick.game_date, now)].filter(Boolean).join(", ");
  const won = play.outcome === "hit";
  const lost = play.outcome === "miss";
  const add = () => {
    if (onSlip) return;
    slip.add(selection);
    navigator.vibrate?.(10);
  };
  return (
    <section aria-labelledby="potd" className="rounded border-[1.5px] border-line-strong bg-surface p-4 sm:p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="potd" className="type-section">{P.title}</h2>
        <button type="button" onClick={() => setInfo(true)}
                className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
          {P.how}
        </button>
      </div>

      <div className="mt-1 flex items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="on-hl relative inline-flex max-w-full py-0.5 pl-0.5 pr-2">
            <span className="hl-band hl-sweep" aria-hidden="true" />
            <Link to={`/players/${pick.league}/${encodeURIComponent(pick.player_id)}`}
                  className="relative truncate text-[1.375rem] font-extrabold leading-7 text-content wdth-100 hover:underline sm:text-2xl">
              <span className="sr-only">{COPY.sheet.topPlay}. </span>{pick.player_name}
            </Link>
          </p>
          <p className="mt-1.5 flex min-w-0 items-center gap-1.5">
            <TeamBadge brand={pick.team_color ? { abbr: pick.team_abbr, color: pick.team_color } : null}
                       abbr={pick.team_abbr} size="sm" />
            <span className="type-table truncate">{where}</span>
          </p>
          <p className="mt-2 text-lg font-semibold leading-6 wdth-100">
            <span className={DIRECTION_CLASSES[pick.direction]?.text}>{lineText(pick.direction, pick.line)}</span>{" "}
            <span className="text-content">{marketWord(marketLabel(pick.prop))}</span>
          </p>
        </div>
        <p className="shrink-0 text-right">
          <span className="type-stat block">{chanceText(pick.probability)}</span>
          <span className="type-agate">{P.chance}</span>
        </p>
      </div>

      <dl className="type-agate mt-3 flex flex-wrap gap-x-5 gap-y-1">
        {pick.recent_avg != null ? (
          <div className="flex gap-1.5"><dt>{COPY.strip.averaging}</dt><dd className="font-semibold text-content">{pick.recent_avg}</dd></div>
        ) : null}
        <div className="flex gap-1.5"><dt>{COPY.strip.expected}</dt><dd className="font-semibold text-content">{oursText(pick.projected)}</dd></div>
        {pick.line_book ? <div><dd>{COPY.sheet.bookLine(bookName(pick.line_book))}</dd></div> : null}
      </dl>

      {play.status ? (
        <p className="mt-2 flex flex-wrap items-baseline gap-2 text-sm text-muted">
          <AvailabilityTag status={play.status} />
          {play.availability === "out" ? COPY.availability.potdOut : play.availability === "uncertain" ? COPY.availability.potdWaiting : null}
        </p>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
        {play.outcome ? (
          <p className={cn("inline-flex items-center gap-1.5 text-[0.9375rem] font-semibold",
                           won ? "text-positive" : lost ? "text-negative" : "text-content")}>
            {won ? <Check className="h-4 w-4" strokeWidth={2.5} aria-hidden="true" />
              : lost ? <X className="h-4 w-4" strokeWidth={2.5} aria-hidden="true" /> : null}
            {P.result(play.outcome, play.actual)}
          </p>
        ) : (
          <Button onClick={add} disabled={onSlip} aria-pressed={onSlip}>{onSlip ? COPY.sheet.onSlip : COPY.sheet.addToSlip}</Button>
        )}
        <Link to={`/matchups/${pick.league}/${pick.game_id}?player=${encodeURIComponent(pick.player_id)}&prop=${encodeURIComponent(pick.prop)}`}
              className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
          {COPY.sheet.openGame}
        </Link>
      </div>
      <HowItsPicked open={info} onClose={() => setInfo(false)} record={record} />
    </section>
  );
}
