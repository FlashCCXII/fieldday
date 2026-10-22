# UX pass (item 23) - jargon audit and screen checklist

Rule: each screen answers one question, answer first, details one tap away,
no raw metrics or internal counts on a default view. Words come from
`frontend/src/copy/index.js` (COPY, GLOSSARY).

| Screen | The one question | Default fields | Changes in this pass |
|---|---|---|---|
| Home | What's on today, and how are my picks doing? | Play of the Day; your picks (record in words, pending); upcoming games; top picks | Play of the Day card; sports as one scrollable row; "We gave these X% · they hit Y%" moved behind a tap (30+ settled); "0 open" removed |
| Players / player page | Should I take this player's line? | We expect, line (editable), chance, add over/under, last 10 games, line history | Line is editable with reset to posted line; "Projection/Call" → "We expect/Chance" with a "?" |
| Teams / team page | How is this team doing, who plays? | Record, schedule, roster | No change needed |
| Matchup screen | What are the picks in this game? | Rosters, markets, chance | "Boom / bust range" → "Worst case to best case" |
| Pick slip | What am I about to save? | Picks, line, side, chance, expected hits | "Bet slip" → "Pick slip"; custom lines labelled |
| My Picks | How did my picks do? | Calendar (default) with each day's result; "71 won · 60 lost · 2 pushed"; N pending only when > 0 | Calendar default saved per user; record in words; chance-vs-result behind a tap; settle note as small helper text |
| Past Weeks | How did the model do this week? | "Our Top Picks hit X of Y"; one card per player, chips hit/missed/didn't play | Rebuilt; MAE, bias, calibration, counts moved to dev mode (admin-only API) |
| Profile (own) | Who am I to others? | Followers, stats | Pick history removed → "View my picks" link |
| Leaderboard / Discover | Who and what is hot? | Trends, popular picks, top pickers | "Bettors" → "Top pickers" |
| Top Picks | What should I pick today? | Picks list; side + sort | Position and market under "More filters (n)" with Reset |
| Settings | How do I set the app up? | Display, Profile, Account, Plan, Your data, Developer (admins) | Regrouped; "Default picks view"; Developer section server-gated |

Remaining technical words on default views: none known. Re-run this audit
when a screen changes. The automated part: `frontend/src/__tests__/noBetCopy.test.js`
fails if user-visible "bet" wording returns.

Usability check still to do (23k): ask 3-5 non-technical people to find
"how did last week go?" and "add a pick to my slip" without help, and note
where they hesitate.
