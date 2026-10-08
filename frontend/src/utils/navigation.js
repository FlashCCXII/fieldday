// src/utils/navigation.js
//
// Back that goes BACK, and scroll that comes back with it.
//
//   useBackLink(fallback)     the in-app "Back" control: history -1 when this
//                             screen was reached from inside the app, else
//                             `fallback` (a direct link / fresh tab).
//   useEnsureBackTarget(fb)   a screen opened directly (first entry in the
//                             tab's history) gets `fb` slotted in BEHIND it,
//                             so the browser's own Back lands in the app on a
//                             sensible page instead of leaving it.
//   <ScrollManager />  (components/layout/ScrollManager.jsx)         remembers the scroll position of every history
//                             entry; Back/Forward restore it (once the page
//                             has rendered tall enough), new pages start at
//                             the top, and filter changes on the same page
//                             (query-string only) don't jump.

import { useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";

// React Router keeps its own index in history.state.idx (0 = first entry).
const historyIndex = () => (typeof window !== "undefined" && window.history.state?.idx) || 0;

export function useBackLink(fallback) {
  const navigate = useNavigate();
  const inApp = historyIndex() > 0;
  return {
    to: fallback,
    onClick: (e) => {
      if (!inApp) return;          // a plain link to the fallback
      e.preventDefault();
      navigate(-1);
    },
  };
}

export function useEnsureBackTarget(fallback) {
  const navigate = useNavigate();
  const location = useLocation();
  const done = useRef(false);
  useEffect(() => {
    if (done.current || historyIndex() > 0) return;
    done.current = true;
    const here = location.pathname + location.search;
    navigate(fallback, { replace: true });
    navigate(here, { state: location.state });
    // Once, on first mount: re-running would stack entries.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}

