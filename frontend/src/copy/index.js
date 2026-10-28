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
    home: "Home",
    players: "Players",
    teams: "Teams",
    myPicks: "My Picks",
    playbook: "Playbook",
    discover: "Discover",
    pastWeeks: "Past Weeks",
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
    customLineHint: (posted) => `Posted line ${posted} - tap to use it`,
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
    settleNote: "Results update automatically the morning after each game.",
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
    compare: ({ n, avg, hit }) =>
      `Across ${n} settled picks, our average chance was ${avg}%; they hit ${hit}%.`,
    compareWhy: "Our chances are estimates. A pick with a 60% chance still misses about 4 times in 10, so this only means something over many picks.",
    ourChanceThen: (p) => `Our chance then: ${p}%`,
    viewMine: "View my picks",
    lost: "this pick lost",
    trackedNoGame: "Pick saved. Set the result yourself once it's played.",
    trackFailed: "Couldn't save this pick.",
    signInToTrack: "Sign in to set a line and save this pick.",
    visibility: "Who can see your picks",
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
    pitch: "Field Pass: unlimited Playbook slips and deeper analytics.",
    monthly: "$4.99 / month",
    yearly: "$39.99 / year",
    yearlySave: "save 33%",
    manage: "Manage billing",
    manageHelp: "Change card, switch monthly/yearly, or cancel - on Stripe's secure page.",
    welcome: "Welcome to Field Pass. Thanks for supporting Field Day.",
    pending: "Payment received - your plan updates in a few seconds.",
    cancelled: "Checkout cancelled. Nothing was charged.",
    testMode: "Test mode: use card 4242 4242 4242 4242, any future date, any CVC.",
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
  pickedSideHit: { label: "Picks that hit", help: "How often the side we leaned toward came true." },
  insideRange: { label: "Stayed in the expected range", help: "How often the result landed between our worst and best case." },
  boom: { label: "Best case", help: "A good night for him - about 1 game in 6 goes higher." },
  bust: { label: "Worst case", help: "A quiet night - about 1 game in 6 goes lower." },
  calibration: { label: "When we said X%, how often it happened", help: "Shown in the details view only." },
  likelihood: { label: "Chance", help: "Our estimate of how likely this side is to hit." },
  projected: { label: "We expected" },
  actual: { label: "He had" },
  push: { label: "Tie with the line", help: "Landed exactly on the line - neither won nor lost." },
  dnp: { label: "Didn't play" },
};
