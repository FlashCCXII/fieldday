// src/hooks/useUrlFilters.js - filter state that lives in the URL (item 26d).
//
// Every filtered screen (Hot & Cold, Top Picks, Players, Teams, Playbook)
// keeps its selection in the query string, so Back returns to the same view
// and a link shares it. Defaults are left out of the URL to keep links short.
// Arrays are comma lists (?sports=nba,nhl).
//
// `remember`: a localStorage key. The last choice is saved there and used
// when the URL doesn't say - "defaulting to the user's last-used" choice.
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

function readRemembered(key) {
  if (!key) return {};
  try {
    return JSON.parse(window.localStorage.getItem(key) || "{}") || {};
  } catch {
    return {};
  }
}

function writeRemembered(key, values) {
  if (!key) return;
  try {
    window.localStorage.setItem(key, JSON.stringify(values));
  } catch {
    /* storage can be unavailable - the URL still works */
  }
}

const decode = (raw, def) => {
  if (Array.isArray(def)) return raw ? raw.split(",").filter(Boolean) : [];
  if (typeof def === "number") return Number.isNaN(Number(raw)) ? def : Number(raw);
  if (typeof def === "boolean") return raw === "1";
  return raw;
};
const encode = (v) => (Array.isArray(v) ? v.join(",") : typeof v === "boolean" ? (v ? "1" : "") : String(v));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/**
 * const [f, set] = useUrlFilters({ sport: "all", stat: "", side: "both" }, { remember: "fieldday-hotcold" })
 * set({ stat: "PTS" }) updates the URL (replace, so filter taps don't fill history).
 */
export function useUrlFilters(defaults, { remember } = {}) {
  const [params, setParams] = useSearchParams();
  const values = useMemo(() => {
    const saved = readRemembered(remember);       // fresh each time the URL changes
    const out = {};
    for (const [k, def] of Object.entries(defaults)) {
      if (params.has(k)) out[k] = decode(params.get(k), def);
      else if (k in saved && typeof saved[k] === typeof def) out[k] = saved[k];
      else out[k] = def;
    }
    return out;
  }, [params, remember, defaults]);

  const set = useCallback((patch) => {
    setParams((cur) => {
      const next = new URLSearchParams(cur);
      for (const [k, v] of Object.entries(patch)) {
        if (!(k in defaults)) continue;
        if (same(v, defaults[k]) || encode(v) === "") next.delete(k);
        else next.set(k, encode(v));
      }
      return next;
    }, { replace: true });
    if (remember) writeRemembered(remember, { ...readRemembered(remember), ...patch });
  }, [setParams, defaults, remember]);

  return [values, set];
}
