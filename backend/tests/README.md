# Tests

Plain scripts, no pytest — run them directly. Each exits non-zero on failure, so
they work as-is in CI.

```bash
cd backend
python tests/test_bet_resolution.py     # unit: sport resolution, verdicts, stable ids
python tests/test_bet_api.py            # end-to-end: schedule, roster, bets, settlement
python tests/test_projection_endpoints.py  # summaries return numbers, not nulls
python tests/test_role_weighting.py     # player movement / role change
python tests/test_defense_factor.py     # opposing-defence adjustment
```

Both run against **in-memory / temp SQLite**, not your real database. They set
`DATABASE_URL` themselves before importing anything, so they can't touch
Postgres even if `.env` is present.

## What they guard

**`test_bet_resolution.py`**

- The reported bug: NBA team ids (ESPN, 1–30) and NFL team ids (1–32) overlap
  almost completely, so a lookup that doesn't branch on the bet's sport returns
  the wrong league's row. The fixtures use deliberately colliding ids (12 and 17
  exist in both leagues, as does game 900) and the test asserts each id resolves
  against its own league's table. It also prints what the old sport-blind
  lookup returned, so the regression is visible rather than just asserted.
- Every settlement path: over, under, exact-landing push, moneyline both ways,
  combined score, team stats, and a DNP voiding rather than losing.
- The cases that must *not* settle: game not yet played, no linked game, and
  SPREAD (whose stored line/direction pair has no unambiguous reading).
- `deterministic_game_ids` being independent of row order, unique, inside a
  32-bit int, and raising on an unmapped team abbreviation.

**`test_bet_api.py`**

- `/schedule` returning upcoming fixtures per league with names drawn from the
  right table.
- `/matchups/{id}/roster` scoping to the two teams, excluding linemen, keeping
  NFL ids as strings and NBA ids as ints, and treating the same integer id as a
  different game per league.
- `/bets/batch` writing a whole slip, and rejecting a payload whose `sport`
  disagrees with the ids it carries.
- `/bets/me` labelling each bet from its own league.
- `/bets/resolve` being idempotent and settling nothing before kickoff.
- `PATCH /bets/{id}` overriding a status, resetting to pending, and 404ing on
  another user's bet.

**`test_projection_endpoints.py`**

- All four summary endpoints returning **actual numbers**, not a full set of
  nulls. This is the one that matters: the two engines return different shapes
  for the same answer (NBA gives dicts; NFL gives Pydantic models on success and
  a bare `{"error": ...}` dict on failure), and code assuming either shape
  against the other raises nothing — it records `None` for every stat, the
  response validates fine against its `Optional[float]` model, and the UI shows
  "No projection data" with a clean log. That shipped twice, in opposite
  directions. Asserting a 200 does not catch it; only asserting values does.
- `projection_field`, the shape-agnostic accessor that replaced both broken
  checks, against models, dicts, nested paths, error dicts, and `None`.
- `3PM`/`3PA` coming back under their aliased keys, which is what the
  frontend's `STAT_LABELS` map expects.

**`test_defense_factor.py`**

- The same player, same form, projected against an elite, an average and a
  porous defence, and asserting the three come out in that order. That ordering
  is the entire feature.
- The stat-to-category map, including the inversion that's easy to get
  backwards: projecting points a team *allows* keys off the opponent's offence,
  not their defence.
- Shrinkage (a two-game sample moves less than a ten-game one), clipping,
  weight scaling, and that `w_defense=0` leaves the projection *bit-identical*
  so the sweep's baseline is honest.
- `as_of` filtering on both the opponent's form and the league baseline — the
  backtest is worthless if either leaks.

Note the fixtures use `date.today()` as their anchor. The league-average query
is bounded to games before `as_of`, so fixtures dated in the future are
invisible to it and every multiplier silently returns 1.0 — which is how the
first version of this test "passed" the guards while proving nothing.

## Adding to CI

Run them in the same workflow as the weekly seed — a schema change that breaks
bet settlement is exactly the kind of thing that otherwise surfaces weeks later
as a wrong number on the history screen.
