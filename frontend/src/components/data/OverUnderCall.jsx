// src/components/data/OverUnderCall.jsx
//
// Both sides, always, with the selected one emphasised.
//
// The first version showed a single percentage with an arrow, representing the
// side the MODEL favoured. That number is invariant - P(over) doesn't change
// when you tap "under" - so it sat there unchanged while the toggle moved, and
// read as though it described the selection. Tap under on a 70% over and you
// saw "70% ▲" next to your under. Exactly backwards.
//
// Showing both removes the ambiguity rather than patching it: there is no
// single number that could be misattributed, because every number is labelled
// with the side it belongs to. Colour and arrow sit inside each side's own
// block, so neither is carrying meaning by position alone.

import React from "react";
import { ArrowDown, ArrowUp, Minus } from "lucide-react";

import { cn } from "../../utils/cn.js";
import { bookFromMargin, formatBookSpread, isSpread } from "../../utils/spread.js";

// Over and under in their pens (DESIGN.md, "Color"), always with the word.
// The chosen side gets a heavy rule in its pen on top; nothing is filled.
const TONE = {
  OVER: { border: "border-over", text: "text-over" },
  UNDER: { border: "border-under", text: "text-under" },
};

function Side({ label, probability, Icon, selected, favoured, side }) {
  const t = TONE[side];
  return (
    <div
      className={cn(
        "flex-1 border-t-[3px] pt-2 transition-colors",
        selected ? t.border : "border-line"
      )}
    >
      <div className="flex items-center gap-1.5">
        <Icon className={cn("h-3.5 w-3.5 shrink-0", t.text)} strokeWidth={2} aria-hidden="true" />
        <span className={cn("text-sm", selected ? "font-bold text-content" : "font-medium text-muted")}>
          {label}
        </span>
        {selected ? <span className="type-agate ml-auto">selected</span> : null}
      </div>

      <p className={cn("type-stat mt-1", t.text)}>
        {probability == null ? "—" : `${Math.round(probability)}%`}
      </p>

      {favoured ? (
        <p className="type-agate">our lean</p>
      ) : (
        // Reserve the row so the two blocks stay the same height.
        <p className="type-agate text-transparent" aria-hidden="true">
          &nbsp;
        </p>
      )}
    </div>
  );
}

/**
 * @param projected  projected stat value
 * @param line       the line the user entered
 * @param pOver      probability of going over that line, 0-100
 * @param pUnder     probability of going under, 0-100 (defaults to 100 - pOver;
 *                   the ladder sends both, each rounded the server's way)
 * @param selected   the side the user has chosen ("OVER" | "UNDER")
 */
export default function OverUnderCall({ projected, line, pOver, pUnder: pUnderIn, selected, market, subjectName }) {
  const spread = isSpread(market);
  if (line === null || line === undefined || line === "" || Number.isNaN(Number(line))) {
    return (
      <div className="border-t-[3px] border-line pt-2 text-sm text-muted">
        Enter a line to see the over and under chances.
      </div>
    );
  }

  const numericLine = Number(line);
  // For spreads `line` is book style and `projected` a margin: compare like
  // with like (a book -7 is a margin of +7).
  const edge = projected - (spread ? -numericLine : numericLine);
  const pUnder = pUnderIn ?? (pOver == null ? null : 100 - pOver);

  // Which side the model leans is decided by the PROBABILITY, not by whether
  // the projection sits above the line. Those are different claims, and for
  // this data they disagree constantly.
  //
  // over_probability() models counting stats as a Gamma, because they're
  // right-skewed and non-negative. Gamma's median is BELOW its mean: a big
  // game drags the average up without making an above-average game likely. So
  // a line sitting exactly ON the projection is not a coin flip - it's around
  // 43% to go over. Comparing the mean to the line called that "leans OVER"
  // and printed it under a sub-50% number.
  //
  // Deriving the lean from pOver makes the contradiction unrepresentable: the
  // label is a reading of the number beside it rather than a second opinion.
  //
  // Worked example - 4.2 receptions, sd 2.4, line 4.2:
  //   mean - line = +0.04  ->  "leans OVER"
  //   P(over)     =  43.1% ->  under is the better side
  const favoured =
    pOver == null
      ? // No probability: fall back to the mean, which is all that's left.
        Math.abs(edge) < 0.05
        ? null
        : edge > 0
          ? "OVER"
          : "UNDER"
      : // Within a point of even isn't a lean, it's noise.
        Math.abs(pOver - 50) < 1
        ? null
        : pOver > 50
          ? "OVER"
          : "UNDER";

  // A projection sitting on the line is worth calling out on its own terms -
  // it's the shape of the distribution, not the edge, that decides the side.
  const onTheLine = Math.abs(edge) < 0.05;

  return (
    <div className="space-y-2">
      <div className="flex gap-2.5">
        <Side
          label={spread ? `${subjectName ?? "Team"} ${formatBookSpread(numericLine)} covers` : `Over ${numericLine}`}
          probability={pOver}
          Icon={ArrowUp}
          side="OVER"
          selected={selected === "OVER"}
          favoured={favoured === "OVER"}
        />
        <Side
          label={spread ? "Doesn't cover" : `Under ${numericLine}`}
          probability={pUnder}
          Icon={ArrowDown}
          side="UNDER"
          selected={selected === "UNDER"}
          favoured={favoured === "UNDER"}
        />
      </div>

      {spread ? (
        <p className="tnum px-1 text-xs text-muted">
          Expected: {subjectName ?? "this team"} {formatBookSpread(bookFromMargin(projected))}
        </p>
      ) : (
      <p className="tnum flex items-center gap-1.5 px-1 text-xs text-muted">
        {onTheLine ? (
          <>
            <Minus className="h-3 w-3 shrink-0" aria-hidden="true" />
            Projected {projected?.toFixed(1)} — right on the line
            {/*
              Deliberately NOT "no edge either way". A line level with the
              projection still favours the under, because these stats are
              right-skewed: the average is pulled up by occasional big games,
              so a typical game lands below it.
            */}
            {pOver == null ? null : `, but big games pull the average up`}
          </>
        ) : (
          <>
            Projected {projected?.toFixed(1)} · {edge > 0 ? "+" : ""}
            {edge.toFixed(1)} vs the line
          </>
        )}
      </p>
      )}
    </div>
  );
}
