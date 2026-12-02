/**
 * The injury designation attached to a projection.
 *
 * Why this is a banner rather than a small badge: for a player who is Out, the
 * projection shown beside it is built entirely from games he played while
 * healthy. The number is not wrong so much as an answer to a question nobody
 * asked, and a subtle badge next to a confident 78.4 reads as decoration. The
 * measurement behind it is blunt - across 2022-2025, 4,572 `Out` designations
 * produced zero box-score lines - so the UI is blunt too.
 *
 * Questionable is a different statement and deliberately reads more calmly:
 * the player is expected to play, and the projection HAS already been reduced
 * by the measured 9.3%. Saying so matters, because otherwise a user who knows
 * about the injury has no way to tell whether the app has accounted for it and
 * will discount the number a second time in their head.
 *
 * Renders nothing when there is no designation. That is the common case (53%
 * of feed rows carry no game status), and it means "nothing on the injury
 * report" - NOT "confirmed healthy". The component stays silent rather than
 * claiming the stronger thing.
 */
import React from "react";
export default function AvailabilityNotice({ status, multiplier, className = "" }) {
  if (!status) return null;

  const normalised = String(status).trim();
  const unavailable = normalised === "Out" || normalised === "Doubtful";

  // Only shown when it actually moved the number. A multiplier of 1.0 on a
  // market the adjustment doesn't touch (passing) would otherwise render as
  // "reduced by 0%", which is worse than saying nothing.
  const reduction =
    multiplier != null && multiplier < 1
      ? Math.round((1 - multiplier) * 100)
      : null;

  // DESIGN.md, "Cautions": a pen label with a mark and a short sentence,
  // never a coloured box.
  const tone = unavailable ? "text-negative" : "text-warning";

  return (
    <p role="status" className={`flex items-baseline gap-1.5 text-sm ${tone} ${className}`}>
      <span aria-hidden="true" className="font-mono font-bold">{unavailable ? "✕" : "!"}</span>
      <span>
        <span className="font-bold">{unavailable ? `Ruled ${normalised.toLowerCase()}.` : `${normalised}.`}</span>{" "}
        {unavailable
          ? "Not expected to play."
          : reduction
            ? `Expected to play. Projection lowered ${reduction}% for the injury.`
            : "Expected to play."}
      </span>
    </p>
  );
}
