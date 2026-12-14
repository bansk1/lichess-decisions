# lichess-decisions

Chess decision-state research on Lichess data: how decision quality breaks down under time pressure, after losses (tilt), and from fatigue.

## Pipeline: setup, decision-event table, blunder rule

Covers the plan's unticked steps for Nov 30 to Dec 20: stream a monthly Lichess file,
keep about 1M blitz and rapid games, build the decision-event table, pick a blunder rule,
and draw the first plot (blunder rate against time left, by rating band).

## Run it (on your Mac, with .venv on)

```
pip install -r requirements.txt
./run_all.sh 2026-11
```

That runs the parser tests, streams `lichess_db_standard_rated_2026-11.pgn.zst` from
database.lichess.org (nothing is saved or unpacked; it stops after 1M blitz/rapid games),
then writes the comparison and plots. Use `--max-games 50000` on `build_tables.py` for a quick trial.

## What you get

| File | What it is |
|---|---|
| `data/games.parquet` | every kept blitz/rapid game: players, ratings, result, time control, start time. Needed later for tilt and fatigue (linking a player's consecutive games). |
| `data/decision_events.parquet` | one row per move, only for games with engine evals and clocks |
| `results/blunder_rules.csv` / `.md` | the six candidate rules side by side |
| `results/blunder_rate_vs_clock.png` | first plot: blunder rate vs % of clock left, by rating band, blitz and rapid |
| `results/rule_sensitivity.png` | the same curve under every rule |

### Decision-event table columns

`game_id, start_utc, player, color, rating, opp_rating, time_control, base_sec, inc_sec, speed,
ply, move_number, san, lichess_glyph, clock_before, clock_after, seconds_spent, clock_frac_before,
eval_before_cp, eval_after_cp, mate_after, win_before, win_after, cp_loss, win_drop, mover_score, termination`

Conventions:
- Evals are flipped to the **mover's** point of view, so `cp_loss` and `win_drop` are always "how much worse did my own move make my position".
- `[%clk]` is time left after the move with the increment already added, so `seconds_spent = clock_before - clock_after + increment`.
- `[%eval]` is the position after the move, so "eval before" is the previous move's eval. Ply 1 has none.
- Mates count as plus or minus 1000 cp (the same cap Win% uses).
- `win_before` / `win_after` use Lichess's own formula: `Win% = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)` ([lichess.org/page/accuracy](https://lichess.org/page/accuracy)).
- The analysis drops each side's first move (the clock isn't running) and games that ended by abandonment.

## Blunder rule

**Pick: a move is a blunder if it drops the mover's Win% by 15 points or more** (`win_drop >= 15`).

Why:
1. It is the line Lichess itself uses for "??" (a drop of 0.3 on its -1 to 1 winning-chance scale, which is 15 points of Win%). That makes it easy to justify in a writeup, and the database's own `??` marks give you a check (`glyph_precision` / `glyph_recall`).
2. It ignores moves that don't change the game. Going from +9 to +6 loses 300 cp but leaves the mover completely winning. Raw centipawn rules count those as blunders, and lopsided positions are common in time scrambles, so a cp rule would inflate exactly the effect you are trying to measure. `decided_share` in the table shows how big that problem is.
3. It reads the same across rating bands, because it measures damage to the result, not engine points.

Keep `cp_loss >= 300` as the robustness check: if the time-pressure curve has the same shape under both rules (`rule_sensitivity.png`, `pressure_ratio` columns), the finding doesn't depend on the definition.

Change the pick only if the real numbers say so: for example, if `win_drop >= 15` fires on under about 1 in 200 moves in the top rating band (too few events to model) or its `pressure_ratio` disagrees sharply with the other rules.

## Limits to keep in mind

- Only games someone asked Lichess to analyse have evals (roughly 6-10%). Those games aren't a random sample, so say so in the writeup, or later run Stockfish on a random subset to check.
- The first ~1M games of a month cover only its first day or so. That is fine for this step and good for linking consecutive games, but check later that the effect holds on other days.

## Tests

`python tests/test_pipeline.py` checks the parser against hand-worked answers in `tests/fixture.pgn` (clock and time-spent maths, eval flipping, mate handling, rating parsing, speed buckets).
