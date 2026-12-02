"""
How far a projection sits from the POSTED line (Dec 2026).

A big gap from a book's line usually means the book knows something the model
doesn't (a backup who just became the starter, an injury, the weather), not
that we found an edge. Across the last 30 days of posted props, 23% of NFL
projections, 7.6% of NBA and 43% of NHL (small lines exaggerate that) were 40%
or more away from the line.

    major       40%+ of the line   -> not featured (Top Picks, Play of the Day,
                                      Playbook pool) and a caution on the pick
    noticeable  25%+ of the line   -> the caution only

Lines under 5 (Dec 2026): a percent means nothing there (on a 0.5 or 1.5
line every gap is "40%"), so the gap is measured in the projection's standard
deviations instead. They used to be left out entirely, and that's how Maxime
Raynaud's rebounds (book 4.5, ours 8, about 1.5 sd) led the all-sports list.
The thresholds are the percent rule's own size in sd: on posted lines of 5+
(the stats snapshot of 2 Dec, 12,446 lines) a 40% gap is typically 0.76 sd and
a 25% gap 0.48 sd, so major is 0.75 sd and noticeable 0.5 sd. That flags 4.2%
of small lines as major, against 6.3% of big ones under the percent rule.
Only posted lines count; our stand-in (recent form) isn't the market's view.
The same thresholds live in frontend/src/utils/lineGap.js.
"""
from typing import Optional

MIN_LINE = 5.0          # below this, the gap is measured in sd
NOTICEABLE = 0.25
MAJOR = 0.40


MAJOR_SDS = 0.75
NOTICEABLE_SDS = 0.5


def level(projected: Optional[float], line: Optional[float], sd: Optional[float] = None) -> Optional[str]:
    """'major', 'noticeable' or None. Lines under MIN_LINE need the projection's sd (None without it)."""
    if projected is None or line is None:
        return None
    if line < MIN_LINE:
        if not sd or sd <= 0:
            return None
        gap_sds = abs(float(projected) - float(line)) / float(sd)
        if gap_sds >= MAJOR_SDS:
            return "major"
        if gap_sds >= NOTICEABLE_SDS:
            return "noticeable"
        return None
    gap = abs(float(projected) - float(line)) / float(line)
    if gap >= MAJOR:
        return "major"
    if gap >= NOTICEABLE:
        return "noticeable"
    return None
