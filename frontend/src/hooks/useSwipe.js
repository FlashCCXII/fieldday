// src/hooks/useSwipe.js
//
// Horizontal swipe on touch screens -> onLeft / onRight. Ignores vertical
// scrolling, short flicks, and swipes that start inside anything scrolling
// sideways (pick strips, chip rows) or marked data-noswipe, so it never
// fights a carousel.
import { useEffect } from "react";

const MIN_DX = 70;

function startsInScroller(el) {
  for (let n = el; n && n !== document.body; n = n.parentElement) {
    if (n.dataset?.noswipe !== undefined) return true;
    if (n.scrollWidth > n.clientWidth + 4) {
      const ox = getComputedStyle(n).overflowX;
      if (ox === "auto" || ox === "scroll") return true;
    }
  }
  return false;
}

export function useSwipe(ref, { onLeft, onRight, enabled = true }) {
  useEffect(() => {
    const el = ref.current;
    if (!el || !enabled) return undefined;
    let start = null;
    const down = (e) => {
      const t = e.touches?.[0];
      start = t && !startsInScroller(e.target) ? { x: t.clientX, y: t.clientY } : null;
    };
    const up = (e) => {
      const t = e.changedTouches?.[0];
      if (!start || !t) return;
      const dx = t.clientX - start.x;
      const dy = t.clientY - start.y;
      start = null;
      if (Math.abs(dx) < MIN_DX || Math.abs(dx) < Math.abs(dy) * 1.5) return;
      if (dx < 0) onLeft?.(); else onRight?.();
    };
    el.addEventListener("touchstart", down, { passive: true });
    el.addEventListener("touchend", up, { passive: true });
    return () => {
      el.removeEventListener("touchstart", down);
      el.removeEventListener("touchend", up);
    };
  }, [ref, onLeft, onRight, enabled]);
}
