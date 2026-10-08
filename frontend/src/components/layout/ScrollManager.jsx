// src/components/layout/ScrollManager.jsx - see utils/navigation.js.
import { useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

const positions = new Map();

export default function ScrollManager() {
  const location = useLocation();
  const type = useNavigationType();
  const lastPath = useRef(location.pathname);

  useEffect(() => {
    if ("scrollRestoration" in window.history) window.history.scrollRestoration = "manual";
  }, []);

  // Keep the current entry's position up to date.
  useEffect(() => {
    const key = location.key;
    const save = () => positions.set(key, window.scrollY);
    window.addEventListener("scroll", save, { passive: true });
    // No save on cleanup: by then the next page has already been scrolled
    // to the top (layout effects run first), which would overwrite this one.
    return () => window.removeEventListener("scroll", save);
  }, [location.key]);

  useLayoutEffect(() => {
    const samePage = lastPath.current === location.pathname;
    lastPath.current = location.pathname;
    if (type === "POP") {
      const y = positions.get(location.key);
      if (y == null) return;
      // Data may still be loading from cache; retry until the page can reach y.
      let tries = 0;
      const tick = () => {
        if (document.documentElement.scrollHeight - window.innerHeight >= y - 4 || tries > 40) {
          window.scrollTo(0, y);
          return;
        }
        tries += 1;
        setTimeout(tick, 50);
      };
      tick();
    } else if (!samePage) {
      window.scrollTo(0, 0);
    }
  }, [location.key, location.pathname, type]);

  return null;
}
