// src/hooks/useEditableLine.js - the line a user is looking at (item 23b).
//
// Until the user touches it, the line follows the posted line (or our fair
// line), so a lines refresh moves it. Once edited, a refresh never overwrites
// it: the user's number stays until they press "Reset to posted line" or open
// a different player/market (resetKey).
import { useCallback, useEffect, useRef, useState } from "react";

const num = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? null : Number(v));

export function useEditableLine({ posted, fair, resetKey }) {
  const suggested = posted ?? fair ?? null;
  const [edited, setEdited] = useState(null);       // the user's string, or null = follow suggested
  const key = useRef(resetKey);
  useEffect(() => {
    if (key.current !== resetKey) {
      key.current = resetKey;
      setEdited(null);
    }
  }, [resetKey]);
  const line = edited ?? (suggested == null ? "" : String(suggested));
  const setLine = useCallback((v) => setEdited(String(v)), []);
  const reset = useCallback(() => setEdited(null), []);
  const value = num(line);
  return {
    line, setLine, reset, value,
    isEdited: edited != null,
    // Custom = differs from a line a book/app actually posted.
    isCustom: posted != null && value != null && value !== Number(posted),
  };
}
