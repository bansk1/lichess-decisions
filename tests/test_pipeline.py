"""Checks the parser against hand-worked answers in tests/fixture.pgn.

    python tests/test_pipeline.py
"""

import math
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import build_tables  # noqa: E402
from lichess_pgn import win_pct  # noqa: E402


def close(a, b, tol=1e-6):
    return a is not None and not (isinstance(a, float) and math.isnan(a)) and abs(a - b) < tol


def main():
    with tempfile.TemporaryDirectory() as d:
        build_tables.main(["--file", str(ROOT / "tests" / "fixture.pgn"), "--out", d])
        games = pd.read_parquet(Path(d) / "games.parquet")
        ev = pd.read_parquet(Path(d) / "decision_events.parquet")

    # Bullet game dropped; blitz and rapid kept; '?' rating read as missing
    assert list(games["game_id"]) == ["testgam1", "testgam3"], games["game_id"].tolist()
    assert list(games["speed"]) == ["blitz", "rapid"]
    assert pd.isna(games.loc[1, "white_elo"]) and games.loc[1, "black_elo"] == 1494
    assert list(games["has_eval"]) == [True, False]

    # Only the evaluated game produces decision events, one per ply
    assert ev["game_id"].unique().tolist() == ["testgam1"] and len(ev) == 10
    r = ev.set_index("ply")

    # Ply 6, Black 3...g6??: eval +0.2 -> -5.5 from Black's view, 37 s spent (175 - 140 + 2)
    assert r.loc[6, "player"] == "bob" and r.loc[6, "rating"] == 1520 and r.loc[6, "opp_rating"] == 1500
    assert close(r.loc[6, "eval_before_cp"], 20) and close(r.loc[6, "eval_after_cp"], -550)
    assert close(r.loc[6, "cp_loss"], 570)
    assert close(r.loc[6, "seconds_spent"], 37) and close(r.loc[6, "clock_before"], 175)
    assert r.loc[6, "lichess_glyph"] == "??" and r.loc[6, "san"] == "g6"
    assert close(r.loc[6, "win_drop"], win_pct(20) - win_pct(-550))
    assert close(r.loc[6, "mover_score"], 1.0)

    # Ply 7, White 4.Qf3??: +5.5 -> -0.3 from White's view, 4 s spent
    assert close(r.loc[7, "cp_loss"], 580) and close(r.loc[7, "seconds_spent"], 4)
    assert close(r.loc[7, "mover_score"], 0.0)

    # Ply 9, White 5.Qb3 allows mate in 2: mate counts as -1000 cp (capped), 165 s spent
    assert r.loc[9, "mate_after"] == -2 and close(r.loc[9, "eval_after_cp"], -1000)
    assert close(r.loc[9, "cp_loss"], 975) and close(r.loc[9, "seconds_spent"], 165)
    assert close(r.loc[9, "clock_frac_before"], 168 / 180)

    # Ply 1 has no eval before it; the last ply has no eval after it
    assert pd.isna(r.loc[1, "eval_before_cp"]) and pd.isna(r.loc[10, "eval_after_cp"])

    # Lichess Win% formula sanity: 0 cp is 50%, symmetric, capped at 1000
    assert close(win_pct(0), 50) and close(win_pct(300) + win_pct(-300), 100)
    assert close(win_pct(5000), win_pct(1000))
    print("All parser checks passed.")


if __name__ == "__main__":
    main()
