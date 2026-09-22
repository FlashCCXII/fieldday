// src/components/slip/SlipProbe.jsx
//
// Renders nothing; prices one slip selection and reports its probability.
// Lets the collapsed slip bar show "expected hits" without mounting the full
// panel. It uses the same query as the panel row, so TanStack Query serves
// both from one request.

import { useEffect } from "react";
import { useProjectionDetail } from "../../hooks/useProjections.js";

export default function SlipProbe({ selection, onProbability }) {
  const line =
    selection.line !== "" && !Number.isNaN(Number(selection.line)) ? Number(selection.line) : null;
  const detail = useProjectionDetail({
    league: selection.league,
    mode: selection.kind === "team" ? "team" : "player",
    subject: { id: selection.subjectId },
    opponent: { id: selection.opponentTeamId },
    isHome: selection.isHome,
    propType: selection.prop,
    line,
    direction: selection.direction,
  });
  const pct = line == null ? null : detail.data?.likelihood?.percentage ?? null;
  useEffect(() => {
    onProbability(selection.key, pct);
  }, [selection.key, pct, onProbability]);
  return null;
}
