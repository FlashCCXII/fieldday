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

Lines under 5 are left out: on a 0.5 or 1.5 line every gap is "40%". Only
posted lines count; our stand-in (recent form) isn't the market's view.
The same thresholds live in frontend/src/utils/lineGap.js.
"""
from typing import Optional

MIN_LINE = 5.0
NOTICEABLE = 0.25
MAJOR = 0.40


def level(projected: Optional[float], line: Optional[float]) -> Optional[str]:
    """'major', 'noticeable' or None."""
    if projected is None or line is None or line < MIN_LINE:
        return None
    gap = abs(float(projected) - float(line)) / float(line)
    if gap >= MAJOR:
        return "major"
    if gap >= NOTICEABLE:
        return "noticeable"
    return None
