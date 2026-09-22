// src/components/slip/slipUtils.js

import { useCallback, useState } from "react";

/** Where a slip row takes you: its projection, in its own matchup. */
export function selectionHref(selection) {
  const who =
    selection.kind === "team"
      ? `team=${selection.isHome ? "home" : "away"}`
      : `player=${encodeURIComponent(selection.subjectId)}`;
  return `/matchups/${selection.league}/${selection.gameId}?${who}&prop=${encodeURIComponent(selection.prop)}`;
}

export function useExpectedHits() {
  const [probs, setProbs] = useState({});
  const report = useCallback((key, pct) => {
    setProbs((cur) => (cur[key] === pct ? cur : { ...cur, [key]: pct }));
  }, []);
  return [probs, report];
}

