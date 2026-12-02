// src/hooks/useNow.js - the current time, ticking once a minute, so "Updated
// 4 min ago" stays true while the page is open.
import { useEffect, useState } from "react";

export function useNow(everyMs = 60000) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), everyMs);
    return () => clearInterval(id);
  }, [everyMs]);
  return now;
}
