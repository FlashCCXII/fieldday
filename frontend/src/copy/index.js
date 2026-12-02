// src/copy/index.js - user-facing words, in one place (item 23a/23g).
//
// Field Day is a projections and pick-tracking tool, not a sportsbook, so the
// product says PICKS: My Picks, pick slip, "save pick" - never "bet". Internal
// names (tables, API fields, hooks like useBets, the /bets endpoints) still
// say bet; in code, "bet" means a saved pick. Change wording HERE, not in
// components, so a rename is one edit.
//
// Intentional exceptions that keep the word: the legal and responsible-gaming
// pages (they describe betting itself), and sportsbook brand names.

export const COPY = {
  nav: {
    today: "Today",
    games: "Games",
    hotCold: "Hot & Cold",
    topPlays: "Top plays",
    more: "More",
    home: "Home",
    players: "Players",
    teams: "Teams",
    myPicks: "My picks",
    playbook: "Playbook",
    discover: "Discover",
    pastWeeks: "Past weeks",
    leaderboard: "Leaderboard",
    profile: "Profile",
    settings: "Settings",
    about: "About",
  },
  slip: {
    title: "Pick slip",
    open: (n) => `Open pick slip (${n} ${n === 1 ? "pick" : "picks"})`,
    collapse: "Collapse pick slip",
    collapsed: "Pick slip (collapsed)",
    signIn: "Sign in to save these picks.",
    save: "Save picks",
    saved: (n) => `Saved ${n} ${n === 1 ? "pick" : "picks"}.`,
    saveFailed: "Couldn't save these picks.",
    viewMine: "View my picks",
    customLine: "custom line",
    customLineHint: (posted) => `Posted line ${posted}. Tap to use it.`,
  },
  picks: {
    title: "My Picks",
    history: "History",
    calendar: "Calendar",
    loadFailed: "Couldn't load your picks",
    empty: "No saved picks yet",
    emptyHint: "Add picks from any game and they'll show up here.",
    noneIn: (filter) => `No ${filter} picks`,
    noneInHint: "Nothing in this category right now.",
    settleNote: "Results show up the morning after each game.",
    deleted: (n) => `Deleted ${n} ${n === 1 ? "pick" : "picks"}.`,
    deleteConfirm: "Delete this pick from your history?",
    pending: (n) => `${n} pending`,
    record: ({ won, lost, push }) =>
      [`${won} won`, `${lost} lost`, push ? `${push} pushed` : null].filter(Boolean).join(" · "),
    filterLabel: "Filter picks",
    calendarBy: "Show picks by",
    byResult: "Result day",
    byPlaced: "Day saved",
    compareTitle: "How your picks compare to our chances",
    compare: ({ n, avg, hit }) => `${n} settled picks. Our average chance: ${avg}%. Hit: ${hit}%.`,
    compareWhy: "A 60% pick still misses about 4 in 10. This only means something over many picks.",
    ourChanceThen: (p) => `Our chance then: ${p}%`,
    viewMine: "View my picks",
    lost: "this pick lost",
    trackedNoGame: "Pick saved. Set the result yourself once it's played.",
    trackFailed: "Couldn't save this pick.",
    signInToTrack: "Sign in to set a line and save this pick.",
    visibility: "Who can see your picks",
  },
  games: {
    offseason: "Offseason",
    // "Back in March. The last results are below." (no date known: just the last results)
    backIn: (month, hasResults) => [month ? `Back in ${month}.` : null, hasResults ? "The last results are below." : null]
      .filter(Boolean).join(" "),
  },
  home: {
    yourPicks: "Your picks",
    settledShowHere: "Settled picks show up here.",
    trackYourPicks: "Save your picks",
    hotUsers: "Hot pickers",
  },
  discover: {
    users: "Top pickers",
    usersSignIn: "Sign in to see other people's picks",
    usersNone: "No qualifying pickers yet",
  },
  auth: { signInBlurb: "Save your picks and see how they did." },
  plan: {
    freeBlurb: "Projections, picks and pick tracking.",
    pitch: "Field Pass gives you unlimited Playbook slips and more stats.",
    monthly: "$4.99 / month",
    yearly: "$39.99 / year",
    yearlySave: "save 33%",
    manage: "Manage billing",
    manageHelp: "Change card, switch plans or cancel. It opens on Stripe's secure page.",
    welcome: "Welcome to Field Pass. Thanks for supporting Field Day.",
    pending: "Payment received. Your plan updates in a few seconds.",
    cancelled: "Checkout cancelled. Nothing was charged.",
    testMode: "Test mode: use card 4242 4242 4242 4242, any future date, any CVC.",
  },
  // Playbook (items 24, 24g). Plain words only (item 25).
  playbook: {
    title: "Playbook",
    subtitle: "Builds a slip from strong picks.",
    signIn: "Sign in to use Playbook",
    signInHint: "It builds a slip from today's strong picks.",
    picks: "Picks",
    chanceLabel: "Only picks with at least this chance",
    generate: "Build a slip",
    regenerate: "New slip",
    regenerateRest: "New picks for the rest",
    addAll: "Add all to my slip",
    added: "Added to your slip",
    intro: "Choose sports and how many picks. Then build a slip.",
    games: (sel, all) => (sel === all ? `Games: All ${all}` : `Games: ${sel} of ${all}`),
    stats: (off) => (off ? `Stats: ${off} off` : "Stats: All"),
    more: (n) => (n ? `More filters (${n})` : "More filters"),
    avgChance: (pct) => `Average chance per pick: ${pct}%`,
    expected: (hits, n) => `We expect about ${Math.round(hits)} of ${n} to hit`,
    details: "Details",
    allHit: (pct, n) => `Chance all ${n} hit: ${pct}%`,
    sameGame: "Some picks share a game. They can win or lose together.",
    slipCode: (seed) => `Slip code: ${seed}`,
    tooFew: (have, want, loosen) => `Only ${have} of ${want} picks fit. To get more: ${loosen}.`,
    noneFit: "No picks fit these filters",
    noneFitHint: "Lines may be updating. Try again soon.",
    skippedNew: (n, games) => `Left out ${n} ${n === 1 ? "player" : "players"} with under ${games} games.`,
    failed: "Couldn't build a slip",
    left: (n) => `${n} free ${n === 1 ? "slip" : "slips"} left today`,
    footer: "Picks are not advice. 18+ only.",
    lock: "Keep this pick",
    unlock: "Unlock",
    swap: "Swap this pick",
    remove: "Remove",
  },
  // Hot & Cold (item 26a). A trend, never a pick.
  hotCold: {
    title: "Hot & Cold",
    subtitle: "Who keeps beating today's line, and who keeps falling short.",
    hot: "Hot",
    cold: "Cold",
    both: "Both",
    last5: "Last 5",
    last10: "Last 10",
    record: (hits, n, side) => `${side === "OVER" ? "Over" : "Under"} in ${hits} of his last ${n}`,
    ourPick: (side, pct) => `Our pick: ${side === "OVER" ? "Over" : "Under"}${pct != null ? ` ${pct}%` : ""}`,
    agree: "We agree",
    disagree: "We disagree",
    role: (n, games) => `Only ${n} of ${games} in his current role`,
    rule: (n) => `Hot: over today's line in at least ${n === 5 ? "4 of his last 5" : "8 of his last 10"} games. Cold: under.`,
    notPicks: "Trends, not picks. Streaks don't last.",
    seeAll: (n) => `See all (${n})`,
    empty: "No hot or cold players right now",
    emptyHint: "This fills in once today's lines are posted.",
  },
  // Injury news (item 27d).
  availability: {
    waiting: "Waiting on news",
    sectionTitle: "Waiting on news",
    sectionHint: "Strong picks on hold. We'll know soon if these players are in.",
    potdWaiting: "His status isn't settled yet. Waiting on news.",
    potdOut: "He's been ruled out. If he doesn't play, this pick won't count.",
    slipOut: "He's out. If he doesn't play, this pick won't count.",
    slipWaiting: "His status isn't settled yet.",
  },
  // Far from the book's posted line (utils/lineGap.js). Daniel's wording.
  lineGap: {
    major: "There's a major gap between the projection and the posted line. Pick with caution.",
    noticeable: "There's a noticeable gap between the projection and the posted line. Pick with caution.",
  },
  // The stat strip (item 25b): labelled numbers, not sentences.
  strip: {
    averaging: "Averaging",
    expected: "Expected",
    line: "Line",
    chance: (p) => `${p}% chance`,
    side: (d) => (d === "OVER" ? "Over" : "Under"),
  },
  // The Sheet (DESIGN.md): Home and the parts every page shares.
  sheet: {
    title: "Today's sheet",
    topPlays: "Top plays",
    marked: (n) => `${n} marked`,
    seeAll: (n) => `See all ${n}`,
    seeAllPlain: "See all",
    form: "Form",
    formNote: "Last 10 vs the line",
    games: "Games",
    nextGames: "Next 7 days",
    noGames: "No games in the next 7 days.",
    noPlays: "No top plays right now. They show up once lines are posted.",
    loadFailed: "We couldn't load this. Try again in a minute.",
    allForm: "All of Hot & Cold",
    columns: { expected: "Expected", chance: "Chance" },
    formMarket: (market, line) => `${market}, line ${line}`,
    topPlay: "Top play",
    updated: (mins) => (mins < 1 ? "Updated just now"
      : mins < 60 ? `Updated ${mins} min ago`
      : `Updated ${Math.floor(mins / 60)} hr ago`),
    late: (names) => `${names} results are late. Picks will settle when they land.`,
    why: (avg, ours, line) => `Averaging ${avg}. We expect ${ours} against a line of ${line}.`,
    whyNoAvg: (ours, line) => `We expect ${ours} against a line of ${line}.`,
    bookLine: (book) => `${book} line`,
    ourLine: "Our line. No app has posted one yet.",
    addToSlip: "Add to slip",
    onSlip: "On your slip",
    openGame: "Open the game",
    rowLabel: (name, market, side, chance) => `${name}, ${market}, ${side}, ${chance}% chance`,
    formLabel: (side, hits, n) => `${side === "OVER" ? "Over" : "Under"} in ${hits} of the last ${n}`,
    record: (hits, n) => `${hits} of ${n}`,
    ourSide: (side, pct) => `We say ${side === "OVER" ? "over" : "under"}${pct != null ? `, ${pct}%` : ""}`,
    final: "Final",
    live: "Live",
    pending: "Pending",
  },
  // Play of the Day (hub/play_of_day.py): one featured pick a day, by a fixed rule.
  potd: {
    title: "Play of the day",
    how: "How it's picked",
    rules: [
      "One pick a day, chosen by a fixed rule.",
      "An app must have posted the line.",
      "It has the highest chance for today or tomorrow.",
      "The same player can't be picked twice in a week.",
      "Once shown, it doesn't change.",
    ],
    past: (hits, n) => `Past plays: ${hits} of ${n} hit.`,
    none: "No past plays yet.",
    seeEvery: "See every one",
    small: "That's a small sample. Give it time.",
    notAdvice: "A featured pick, not advice.",
    chance: "chance",
    result: (outcome, actual) => {
      const word = { hit: "Hit", miss: "Missed", dnp: "Didn't play", push: "Tie with the line" }[outcome] ?? "Settled";
      return actual != null && outcome !== "dnp" ? `${word}. He had ${actual}.` : `${word}.`;
    },
  },
  misc: {
    pickSide: "Pick side",
    yourLine: (l) => ` Your line is ${l}.`,
  },
};

// 23g: technical term -> what regular users see. Anything not listed is
// either already plain or belongs in dev mode only.
export const GLOSSARY = {
  mae: { label: "Average miss", help: "How far off we were on average, in the stat's own units." },
  bias: { label: "Ran high / ran low", help: "Whether we tended to expect too much or too little." },
  pickedSideHit: { label: "Picks that hit", help: "How often our side came true." },
  insideRange: { label: "Stayed in the expected range", help: "How often the result landed between our worst and best case." },
  boom: { label: "Best case", help: "A good night for him. About 1 game in 6 goes higher." },
  bust: { label: "Worst case", help: "A quiet night. About 1 game in 6 goes lower." },
  calibration: { label: "When we said X%, how often it happened", help: "Shown in the details view only." },
  likelihood: { label: "Chance", help: "How likely this side is to hit." },
  projected: { label: "We expected" },
  actual: { label: "He had" },
  push: { label: "Tie with the line", help: "Landed right on the line. It neither won nor lost." },
  dnp: { label: "Didn't play" },
  line: { label: "Line", help: "The number to beat." },
  averaging: { label: "Averaging", help: "His average over his last 10 games." },
  averagingNba: { label: "Averaging", help: "His average over his last 15 games." },
  expected: { label: "Expected", help: "What we expect from him in this game." },
};

/** "Averaging" means a different window per sport (backend recent_games). */
export const averagingTerm = (league) => (league === "nba" ? "averagingNba" : "averaging");

/** "Anthony Black · Under 4 assists · 79% chance" (item 25c). */
export function pickTitle({ player_name, direction, line, statLabel, probability }) {
  return [player_name, `${COPY.strip.side(direction)} ${line} ${statLabel.toLowerCase()}`,
          probability != null ? COPY.strip.chance(probability) : null].filter(Boolean).join(" · ");
}
