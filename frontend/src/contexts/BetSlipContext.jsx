// src/contexts/BetSlipContext.jsx
//
// One running bet slip for the whole session.
//
// It used to be `useState({})` inside MatchupPage. React Router unmounts that
// component on navigation, so every selection was silently discarded the
// moment the user opened a different matchup - they'd come back to an empty
// slip with nothing explaining where it went. A slip is a cart: it belongs to
// the session, not to the screen it was filled from.
//
// Two consequences of going session-wide, both handled here rather than at the
// call sites:
//
//   * Keys must be unique across matchups. `${playerId}::${prop}` was fine
//     inside one game and is not fine globally - NBA player ids are integers
//     and NFL ids are strings, so they can't collide, but the SAME player in
//     two different weeks absolutely can. The key carries league and game.
//
//   * Each selection has to carry its own league/game/opponent. The submit
//     payload previously read those from the route, which only worked because
//     every selection necessarily came from the page you were standing on.
//
// Persisted to localStorage so a refresh doesn't discard a half-built slip,
// and pruned on read so it can't resurface pointing at games that have already
// been played.

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

const STORAGE_KEY = "fieldday.betslip.v1";

// A slip left overnight is still useful; one left a week ago is clutter that
// refers to finished games.
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

const BetSlipContext = createContext(null);

export function selectionKey({ league, gameId, subjectId, prop, kind = "player" }) {
  // `kind` is in the key because a team and a player can share an id. NBA
  // player ids and team ids are both plain integers from different sequences,
  // so "PTS on subject 12" is ambiguous without it - one selection would
  // silently overwrite the other.
  return `${league}:${gameId}:${kind}:${subjectId}::${prop}`;
}

/**
 * Drop selections that are no longer actionable.
 *
 * Two rules, both deliberately conservative - removing a pick the user still
 * wanted is worse than briefly showing one they don't:
 *
 *   * the game has already been played, so there's nothing left to bet on;
 *   * the selection is over a day old, which means it survived a browser
 *     restart rather than a navigation.
 *
 * Note the game check is by DATE, not kickoff time: `game_date` is all the
 * schedule gives us, so a pick stays visible during the game it refers to.
 * Kickoff-accurate expiry would need a timestamp the API doesn't currently
 * return, and guessing at one would expire early-window games too soon.
 */
export function pruneSelections(selections, now = Date.now()) {
  const today = new Date(now).toISOString().slice(0, 10);
  const kept = {};
  for (const [key, selection] of Object.entries(selections || {})) {
    if (selection?.gameDate && selection.gameDate < today) continue;
    if (selection?.addedAt && now - selection.addedAt > MAX_AGE_MS) continue;
    kept[key] = selection;
  }
  return kept;
}

// Spread selections saved before 24 Sept 2026 hold a MARGIN (+7 = wins by 7);
// the slip now holds spreads book style (-7 = favoured by 7) and converts on
// submit. Flip the old ones once, and mark every spread with its basis.
function migrateSpreads(selections) {
  const out = {};
  for (const [key, s] of Object.entries(selections)) {
    if (String(s?.prop).toUpperCase() === "SPREAD" && s.lineBasis !== "book") {
      const n = Number(s.line);
      out[key] = { ...s, lineBasis: "book",
                   line: s.line === "" || Number.isNaN(n) ? s.line : String(n === 0 ? 0 : -n) };
    } else {
      out[key] = s;
    }
  }
  return out;
}

function readStored() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    // Anything that isn't a plain object is a different version's data or a
    // corrupted write. Starting empty beats crashing on load.
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    return migrateSpreads(pruneSelections(parsed));
  } catch {
    // Safari in private mode throws on localStorage access, and a malformed
    // JSON blob shouldn't take the app down. An empty slip is a safe default.
    return {};
  }
}

export function BetSlipProvider({ children }) {
  const [selections, setSelections] = useState(readStored);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(selections));
    } catch {
      // Storage full or unavailable. The in-memory slip still works for this
      // session, which is the behaviour we had before persistence existed.
    }
  }, [selections]);

  const add = useCallback((selection) => {
    const key = selectionKey(selection);
    setSelections((current) => ({
      ...current,
      [key]: {
        ...selection, key, addedAt: Date.now(),
        ...(String(selection.prop).toUpperCase() === "SPREAD" ? { lineBasis: "book" } : {}),
      },
    }));
    return key;
  }, []);

  const update = useCallback((key, patch) => {
    setSelections((current) =>
      current[key] ? { ...current, [key]: { ...current[key], ...patch } } : current
    );
  }, []);

  const remove = useCallback((key) => {
    setSelections((current) => {
      const { [key]: _gone, ...rest } = current;
      return rest;
    });
  }, []);

  const clear = useCallback(() => setSelections({}), []);

  const value = useMemo(() => {
    const list = Object.values(selections);
    return {
      selections,
      list,
      count: list.length,
      add,
      update,
      remove,
      clear,
      has: (key) => Boolean(selections[key]),
    };
  }, [selections, add, update, remove, clear]);

  return <BetSlipContext.Provider value={value}>{children}</BetSlipContext.Provider>;
}

export function useBetSlip() {
  const context = useContext(BetSlipContext);
  if (!context) {
    throw new Error("useBetSlip must be used inside a BetSlipProvider");
  }
  return context;
}
