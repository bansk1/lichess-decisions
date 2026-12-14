"""Stream one month of Lichess games and build two tables.

    data/games.parquet            every kept blitz/rapid game (for tilt and fatigue later)
    data/decision_events.parquet  one row per move, only for games with engine evals and clocks

The monthly file is ~30 GB compressed, so it is never saved or unpacked:
we read the compressed bytes over the network, decompress them as they arrive,
and stop once we have enough games.

Examples
    python src/build_tables.py --month 2026-11                     # stream from Lichess
    python src/build_tables.py --file data/lichess_db_standard_rated_2026-11.pgn.zst
    python src/build_tables.py --month 2026-11 --max-games 50000   # quick trial run
"""

from __future__ import annotations

import argparse
import io
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lichess_pgn import (  # noqa: E402
    decision_events, game_row, iter_games, parse_movetext, parse_time_control, speed_from_tc,
)

URL = "https://database.lichess.org/standard/lichess_db_standard_rated_{month}.pgn.zst"


def open_lines(month: str | None, file: str | None):
    """Return a text stream of PGN lines, decompressing .zst on the fly."""
    if file:
        raw = open(file, "rb")
        name = file
    else:
        name = URL.format(month=month)
        req = urllib.request.Request(name, headers={"User-Agent": "lichess-decision-research"})
        raw = urllib.request.urlopen(req)
    print(f"Reading {name}", flush=True)
    if name.endswith(".zst"):
        raw = zstandard.ZstdDecompressor(max_window_size=2**31).stream_reader(raw)
    return io.TextIOWrapper(raw, encoding="utf-8", errors="replace")


S, I, F, B, T = pa.string(), pa.int32(), pa.float64(), pa.bool_(), pa.timestamp("s")
GAMES_SCHEMA = pa.schema([
    ("game_id", S), ("start_utc", T), ("event", S), ("white", S), ("black", S),
    ("white_elo", I), ("black_elo", I), ("white_rating_diff", I), ("black_rating_diff", I),
    ("result", S), ("time_control", S), ("base_sec", I), ("inc_sec", I), ("speed", S),
    ("termination", S), ("eco", S), ("opening", S), ("n_plies", I), ("has_clock", B), ("has_eval", B),
])
EVENTS_SCHEMA = pa.schema([
    ("game_id", S), ("start_utc", T), ("player", S), ("color", S), ("rating", I), ("opp_rating", I),
    ("time_control", S), ("base_sec", I), ("inc_sec", I), ("speed", S), ("ply", I), ("move_number", I),
    ("san", S), ("lichess_glyph", S), ("clock_before", F), ("clock_after", F), ("seconds_spent", F),
    ("clock_frac_before", F), ("eval_before_cp", F), ("eval_after_cp", F), ("mate_after", I),
    ("win_before", F), ("win_after", F), ("cp_loss", F), ("win_drop", F), ("mover_score", F),
    ("termination", S),
])


class ChunkWriter:
    """Append rows to a parquet file in chunks so memory stays small."""

    def __init__(self, path: Path, schema: pa.Schema, chunk: int = 200_000):
        self.path, self.schema, self.chunk = path, schema, chunk
        self.rows, self.writer, self.n = [], None, 0

    def add(self, rows):
        self.rows.extend(rows)
        if len(self.rows) >= self.chunk:
            self.flush()

    def flush(self):
        if not self.rows:
            return
        table = pa.Table.from_pandas(pd.DataFrame(self.rows, columns=self.schema.names),
                                     schema=self.schema, preserve_index=False)
        if self.writer is None:
            self.writer = pq.ParquetWriter(self.path, self.schema)
        self.writer.write_table(table)
        self.n += len(self.rows)
        self.rows = []

    def close(self):
        self.flush()
        if self.writer:
            self.writer.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--month", help="YYYY-MM, streamed from database.lichess.org")
    src.add_argument("--file", help="a local .pgn or .pgn.zst file")
    ap.add_argument("--max-games", type=int, default=1_000_000,
                    help="stop after keeping this many blitz/rapid games (default 1,000,000)")
    ap.add_argument("--speeds", default="blitz,rapid")
    ap.add_argument("--out", default="data")
    args = ap.parse_args(argv)

    speeds = set(args.speeds.split(","))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    games_w = ChunkWriter(out / "games.parquet", GAMES_SCHEMA, chunk=100_000)
    events_w = ChunkWriter(out / "decision_events.parquet", EVENTS_SCHEMA)

    seen = kept = with_eval = 0
    t0 = time.time()
    try:
        for headers, movetext in iter_games(open_lines(args.month, args.file)):
            seen += 1
            if not headers.get("Event", "").startswith("Rated"):
                continue
            base, inc = parse_time_control(headers.get("TimeControl", ""))
            if speed_from_tc(base, inc) not in speeds:
                continue
            # Full move parsing is slow, so only do it for games with engine evals
            if "[%eval" in movetext:
                plies = parse_movetext(movetext)
                g = game_row(headers, plies)
            else:
                g = game_row(headers, [])
                g["n_plies"] = movetext.count("[%clk")
                g["has_clock"] = g["n_plies"] > 0
            kept += 1
            games_w.add([g])
            if g["has_eval"] and g["has_clock"]:
                with_eval += 1
                events_w.add(decision_events(g, plies))
            if kept % 50_000 == 0:
                rate = seen / (time.time() - t0)
                print(f"  read {seen:,} games ({rate:,.0f}/s), kept {kept:,} blitz/rapid, "
                      f"{with_eval:,} with evals", flush=True)
            if kept >= args.max_games:
                break
    finally:
        games_w.close()
        events_w.close()

    print(f"Done in {time.time() - t0:,.0f}s. Read {seen:,} games, kept {kept:,} blitz/rapid "
          f"({with_eval:,} with evals and clocks, {events_w.n:,} decision events).")
    print(f"Wrote {out / 'games.parquet'} and {out / 'decision_events.parquet'}")


if __name__ == "__main__":
    main()
