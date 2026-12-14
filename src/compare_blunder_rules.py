"""Compare candidate blunder rules on the decision-event table, then draw first plots.

    python src/compare_blunder_rules.py                 # reads data/decision_events.parquet
    python src/compare_blunder_rules.py --events path --out results

Writes to results/:
    blunder_rules.csv           one row per rule, the numbers used to choose
    blunder_rules.md            the same table, readable
    blunder_rate_vs_clock.png   blunder rate against time left, by rating band (chosen rule)
    rule_sensitivity.png        the same curve under every rule, to see if the shape survives

What each comparison column means
    per_100_moves        how often the rule fires
    band_ratio           rate in the lowest rating band / rate in the highest band
    decided_share        % of flagged moves made when the game was already decided
                         (mover's eval already beyond +/-5 pawns). High = the rule is
                         flagging noise like +9 -> +6, which changes nothing.
    score_gap            mean of (final score - Win% before the move) on flagged moves.
                         More negative = flagged moves really did cost games.
    pressure_ratio       blunder rate with <10% of base time left / rate with >=50% left.
                         The plan's main question. If this stays well above 1 under
                         every rule, the time-pressure effect isn't an artefact of the rule.
    pressure_ratio_min/max  that ratio's range across rating bands (robustness check)
    glyph_precision/recall  agreement with Lichess's own "??" marks, when present
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

RULES = {
    "cp_loss >= 100": ("cp_loss", 100),
    "cp_loss >= 200": ("cp_loss", 200),
    "cp_loss >= 300": ("cp_loss", 300),
    "win_drop >= 10": ("win_drop", 10),
    "win_drop >= 15": ("win_drop", 15),   # Lichess's own blunder line (0.3 on its -1..1 scale)
    "win_drop >= 20": ("win_drop", 20),
}
CHOSEN = "win_drop >= 15"
BANDS = [0, 1200, 1600, 2000, 4000]
BAND_LABELS = ["<1200", "1200-1599", "1600-1999", "2000+"]
CLOCK_BINS = [0, 0.05, 0.10, 0.20, 0.35, 0.50, 0.75, 1.0001]
CLOCK_MIDS = [2.5, 7.5, 15, 27.5, 42.5, 62.5, 87.5]
# Ordinal blue ramp (light -> dark = low -> high rating), from the reference palette
BAND_COLORS = ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]


def to_markdown(df: pd.DataFrame) -> str:
    head = "| " + " | ".join(df.columns) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    body = ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([head, sep, *body])


def load(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    keep = (
        df["eval_before_cp"].notna()
        & df["eval_after_cp"].notna()
        & df["clock_after"].notna()
        & (df["ply"] > 2)                      # first move each: clock isn't running yet
        & df["rating"].notna()
        & df["termination"].isin(["Normal", "Time forfeit"])
    )
    df = df[keep].copy()
    df["band"] = pd.cut(df["rating"], BANDS, labels=BAND_LABELS, right=False)
    df["clock_bin"] = pd.cut(df["clock_frac_before"].clip(0, 1), CLOCK_BINS, right=False)
    for name, (col, thr) in RULES.items():
        df[name] = df[col] >= thr
    return df


def compare(df: pd.DataFrame) -> pd.DataFrame:
    low = df["clock_frac_before"] < 0.10
    high = df["clock_frac_before"] >= 0.50
    decided = df["eval_before_cp"].abs() >= 500
    glyph = df["lichess_glyph"].eq("??")
    has_glyphs = df["lichess_glyph"].notna().any()
    rows = []
    for name in RULES:
        f = df[name]
        by_band = df.groupby("band", observed=True)[name].mean()
        ratios = []
        for _, g in df.groupby("band", observed=True):
            lo, hi = g.loc[g["clock_frac_before"] < 0.10, name], g.loc[g["clock_frac_before"] >= 0.50, name]
            if len(lo) >= 200 and len(hi) >= 200 and hi.mean() > 0:
                ratios.append(lo.mean() / hi.mean())
        flagged = df[f]
        rows.append({
            "rule": name,
            "flagged_moves": int(f.sum()),
            "per_100_moves": 100 * f.mean(),
            **{f"per_100_{b}": 100 * by_band.get(b, np.nan) for b in BAND_LABELS},
            "band_ratio": by_band.iloc[0] / by_band.iloc[-1] if len(by_band) > 1 else np.nan,
            "decided_share": 100 * (f & decided).sum() / max(f.sum(), 1),
            "score_gap": (flagged["mover_score"] - flagged["win_before"] / 100).mean(),
            "pressure_ratio": f[low].mean() / f[high].mean() if f[high].mean() > 0 else np.nan,
            "pressure_ratio_min": min(ratios) if ratios else np.nan,
            "pressure_ratio_max": max(ratios) if ratios else np.nan,
            "glyph_precision": 100 * (f & glyph).sum() / max(f.sum(), 1) if has_glyphs else np.nan,
            "glyph_recall": 100 * (f & glyph).sum() / max(glyph.sum(), 1) if has_glyphs else np.nan,
        })
    return pd.DataFrame(rows)


def curve(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Blunder rate (per 100 moves) by clock bin and rating band, with move counts."""
    g = df.groupby(["band", "clock_bin"], observed=True)[rule].agg(["mean", "size"]).reset_index()
    g["per_100"] = 100 * g["mean"]
    g["clock_mid"] = g["clock_bin"].map(dict(zip(sorted(df["clock_bin"].dropna().unique()), CLOCK_MIDS)))
    return g


def plot_curves(ax, df, rule, min_moves=300, label_ends=True):
    c = curve(df, rule)
    for band, color in zip(BAND_LABELS, BAND_COLORS):
        s = c[(c["band"] == band) & (c["size"] >= min_moves)].sort_values("clock_mid")
        if s.empty:
            continue
        ax.plot(s["clock_mid"], s["per_100"], color=color, lw=2, marker="o", ms=4, label=band)
        if label_ends:
            ax.annotate(band, (s["clock_mid"].iloc[-1], s["per_100"].iloc[-1]),
                        xytext=(6, 0), textcoords="offset points", va="center",
                        fontsize=9, color="#191919")
    ax.set_xlim(0, 100)
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color="#e6e6e6", lw=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#9c9c9c")
    ax.tick_params(colors="#666666")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", default="data/decision_events.parquet")
    ap.add_argument("--out", default="results")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    df = load(Path(args.events))
    print(f"{len(df):,} usable moves from {df['game_id'].nunique():,} games")
    table = compare(df)
    table.to_csv(out / "blunder_rules.csv", index=False)
    show = table.round(2)
    (out / "blunder_rules.md").write_text(
        f"Moves analysed: {len(df):,} from {df['game_id'].nunique():,} games\n\n"
        + to_markdown(show) + "\n"
    )
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(show.to_string(index=False))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    speeds = [s for s in ("blitz", "rapid") if (df["speed"] == s).sum() > 0]
    fig, axes = plt.subplots(1, len(speeds), figsize=(6 * len(speeds), 4.2), sharey=True, squeeze=False)
    for ax, sp in zip(axes[0], speeds):
        plot_curves(ax, df[df["speed"] == sp], CHOSEN)
        ax.set_title(f"{sp.capitalize()}", loc="left", fontsize=11, color="#191919")
        ax.set_xlabel("Time left before the move (% of starting clock)", color="#666666")
    axes[0][0].set_ylabel(f"Blunders per 100 moves ({CHOSEN} Win%)", color="#666666")
    fig.suptitle("Blunder rate by time left on the clock, by rating band", x=0.01, ha="left", fontsize=13, color="#191919")
    fig.tight_layout()
    fig.savefig(out / "blunder_rate_vs_clock.png", dpi=160)

    fig, axes = plt.subplots(2, 3, figsize=(14, 7.5), squeeze=False)
    for ax, rule in zip(axes.flat, RULES):
        plot_curves(ax, df, rule, label_ends=False)
        ax.set_title(rule, loc="left", fontsize=10, color="#191919")
    axes[0][0].legend(title="Rating", frameon=False, fontsize=8)
    fig.supxlabel("Time left before the move (% of starting clock)", color="#666666")
    fig.supylabel("Blunders per 100 moves", color="#666666")
    fig.suptitle("Does the time-pressure curve survive every blunder rule? (blitz + rapid)",
                 x=0.01, ha="left", fontsize=13, color="#191919")
    fig.tight_layout()
    fig.savefig(out / "rule_sensitivity.png", dpi=160)
    print(f"Wrote results to {out}/")


if __name__ == "__main__":
    main()
