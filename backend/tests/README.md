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
python tests/test_error_concentration.py   # is the MAE outliers, or ordinary misses?
```

Or all of them:

```bash
for f in tests/test_*.py; do python "$f" || echo "FAILED $f"; done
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

**`test_error_concentration.py`**

- The diagnostic that answers "is the model accurate except on outlier games?"
  — a question MAE cannot answer (it's an average), the tail table cannot
  answer (it counts extreme residuals without weighing them), and kurtosis
  cannot answer (symmetric, and dominated by one sample).
- `SKEW_TABLE` — the benchmark the whole diagnostic is read against — verified
  row by row against simulated Gammas of that skew, rather than by repeating
  the algebra, so a derivation error can't pass by agreeing with itself. It
  caught one immediately: the worst-25% constant was written as 50.8 and is
  51.60.
- That the null **rises with skew**, which is the property that stops the
  diagnostic inventing failure modes. A right-skewed market concentrates more
  than a normal with nothing wrong with it, so a fixed normal null reads real
  RECEIVING_YARDS residuals as +3.3 ("elevated") where the correct null reads
  −1.5 ("on the null"). Same data, opposite conclusions; the test pins both
  numbers so the regression can't come back quietly.
- That an outlier-driven mixture separates from a normal by ~18 points, well
  clear of the 8-point threshold, so the verdict line means something at the
  few-hundred-row sample size a real market has.
- Scale invariance (receiving yards and receptions read against one
  benchmark), sign-independence (it's magnitude, not bias), and that removing
  the largest errors lowers the MAE — an inverted sort would corrupt the
  headline numbers while still looking plausible.

The arithmetic lives in `analysis/error_concentration.py` rather than inline
in `backtest.py`, because `backtest.py` builds a database engine at import —
so anything inside it can only be "tested" by re-implementing it in the test,
which tests the copy. This project has already lost a day to that exact shape:
a seeder change verified by grep passed all 417 tests while being broken.

**`test_probe_injuries.py`**

- Guards `analysis/probe_injuries.py`, which answers "is there a raw effect in
  the injury feed?" *before* any adjustment gets built. After six consecutive
  model changes measured as noise, that go/no-go call is load-bearing — so the
  instrument making it needs its own test.
- **Two-sided by design.** The fixture plants both a genuinely suppressed
  group (production at 55% of the player's own mean) and an untouched one, in
  equal sizes, and asserts the probe returns `REAL` for the first and `noise`
  for the second. A one-sided test would pass on a probe that says "no signal"
  to everything — which is the dangerous failure here, because it agrees with
  the prior and would be believed.
- That the measured ratio *recovers the planted factor* (~0.55), not merely
  that it sits below 1 — a biased estimator would satisfy the weaker claim.
- The coverage arithmetic in section C, since that percentage is the ceiling
  on the whole feature and a loose join would inflate it into justifying a
  build the real data doesn't support.

No network: the feed is a synthetic DataFrame shaped like `import_injuries`.

## CI

`.github/workflows/tests.yml` runs every `tests/test_*.py` on each push and
pull request, and builds the frontend. It reports every failing file rather
than stopping at the first.

Install `requirements-dev.txt`, not `requirements.txt`: FastAPI's TestClient
needs `httpx`, which it doesn't declare.

Still to do: run the suite against Postgres as well as SQLite. Several past
production bugs were Postgres-only (see `docs/AUDIT-2026-09.md`, 3.5).
