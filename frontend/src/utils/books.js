// src/utils/books.js
//
// Sportsbooks / DFS apps: display names for the Odds API keys we receive
// (posted lines), and the "where did you place it?" choices on the slip.

export const BOOK_NAMES = {
  prizepicks: "PrizePicks", underdog: "Underdog", pick6: "DK Pick6", dabble_us_dfs: "Dabble",
  draftkings: "DraftKings", fanduel: "FanDuel", betmgm: "BetMGM", williamhill_us: "Caesars",
  betrivers: "BetRivers", fanatics: "Fanatics", espnbet: "theScore Bet",
};

export const bookName = (key) => (key ? BOOK_NAMES[key] ?? key : null);

/** What the slip offers. Stored on the bet as typed - it's the user's label. */
export const PLACED_BOOKS = [
  "PrizePicks", "Underdog", "DK Pick6", "DraftKings", "FanDuel", "BetMGM", "Caesars",
  "ESPN Bet", "Fanatics", "BetRivers", "Other",
];

const KEY = "fieldday.placedBook";

/** Last book the user picked, remembered so tracking stays one tap. */
export function preferredBook() {
  try {
    return window.localStorage.getItem(KEY) || "";
  } catch {
    return "";
  }
}

export function rememberBook(book) {
  try {
    if (book) window.localStorage.setItem(KEY, book);
    else window.localStorage.removeItem(KEY);
  } catch {
    // private mode etc. - the choice just isn't remembered
  }
}
