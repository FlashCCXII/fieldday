// src/components/slip/useSlipRail.js - the wide-screen slip rail (AppShell).
import { useEffect, useRef, useState } from "react";

const RAIL_KEY = "fieldday-slip-rail";

/**
 * The wide-screen slip rail's state. Hidden while the slip is empty; with
 * picks it's open or collapsed to a thin tab (remembered on this device).
 * Adding the first pick opens it, so a new pick is never silently tucked away.
 */
export function useSlipRail(count) {
  const [collapsed, setCollapsed] = useState(() => {
    try { return window.localStorage.getItem(RAIL_KEY) === "collapsed"; } catch { return false; }
  });
  const prev = useRef(count);
  useEffect(() => {
    if (prev.current === 0 && count > 0) setCollapsed(false);
    prev.current = count;
  }, [count]);
  useEffect(() => {
    try { window.localStorage.setItem(RAIL_KEY, collapsed ? "collapsed" : "open"); } catch { /* private mode */ }
  }, [collapsed]);
  const state = !count ? "hidden" : collapsed ? "collapsed" : "open";
  return { state, collapse: () => setCollapsed(true), expand: () => setCollapsed(false) };
}
