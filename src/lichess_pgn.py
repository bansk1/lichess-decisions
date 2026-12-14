"""Parse Lichess database PGN text into game rows and decision-event rows.

Pure functions, no I/O, so they can be tested on a small PGN string.

Lichess database PGN looks like this (one game):

    [Event "Rated Blitz game"]
    [Site "https://lichess.org/abcd1234"]
    [White "alice"]
    ...
    [TimeControl "180+2"]

    1. e4 { [%eval 0.17] [%clk 0:03:00] } 1... e5 { [%eval 0.19] [%clk 0:03:00] } 2. Nf3 ...

Conventions used here (worth knowing before you analyse anything):
- [%clk] is the mover's remaining time right AFTER the move, with the
  increment already added. So seconds spent = clock_before - clock_after + increment.
- [%eval] is the engine evaluation of the position AFTER the move, from
  WHITE's point of view, in pawns ("0.17") or as a mate ("#3", "#-2").
  So the eval before ply k is the eval after ply k-1. Ply 1 has no "before" eval.
- Only games someone asked Lichess to analyse carry [%eval] (roughly 6-10%).
"""

from __future__ import annotations

import math
import re
from datetime import datetime

# Lichess's own Win% formula (https://lichess.org/page/accuracy):
#   Win% = 50 + 50 * (2 / (1 + exp(-0.00368208 * centipawns)) - 1)
WIN_K = 0.00368208
CP_CAP = 1000  # cap centipawns so +12 and +25 both read as "completely winning"

HEADER_RE = re.compile(r'^\[(\w+) "(.*)"\]\s*$')
TOKEN_RE = re.compile(
    r"\{(?P<comment>[^}]*)\}"          # { [%eval 0.17] [%clk 0:03:00] }
    r"|(?P<movenum>\d+\.(?:\.\.)?)"      # 1.  or  1...
    r"|(?P<result>1-0|0-1|1/2-1/2|\*)"   # game result
    r"|(?P<nag>\$\d+)"                   # numeric annotation glyph
    r"|(?P<san>[^\s{}]+)"                # a move in SAN, maybe with ?, ?!, !
)
EVAL_RE = re.compile(r"\[%eval\s+([^\]\s]+)")
CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]")
GLYPH_RE = re.compile(r"([?!]+)$")


def win_pct(cp: float | None) -> float | None:
    """Win% (0-100) for the side whose point of view cp is from."""
    if cp is None or (isinstance(cp, float) and math.isnan(cp)):
        return None
    cp = max(-CP_CAP, min(CP_CAP, cp))
    return 50 + 50 * (2 / (1 + math.exp(-WIN_K * cp)) - 1)


def parse_eval(text: str) -> tuple[float | None, int | None]:
    """Return (centipawns from White's view, mate_in from White's view).

    Mates are turned into +/-CP_CAP centipawns so they sit at the edge of the scale.
    """
    if text.startswith("#"):
        n = int(text[1:])
        # "#0" doesn't appear in Lichess exports; treat sign of n as who mates
        return (CP_CAP if n > 0 else -CP_CAP), n
    return float(text) * 100.0, None


def parse_clock(h: str, m: str, s: str) -> float:
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_time_control(tc: str) -> tuple[int | None, int | None]:
    if not tc or tc == "-" or "+" not in tc:
        return None, None
    base, inc = tc.split("+", 1)
    return int(base), int(inc)


def speed_from_tc(base: int | None, inc: int | None) -> str:
    """Lichess speed buckets, using estimated duration = base + 40 * increment."""
    if base is None:
        return "correspondence"
    est = base + 40 * inc
    if est < 30:
        return "ultrabullet"
    if est < 180:
        return "bullet"
    if est < 480:
        return "blitz"
    if est < 1500:
        return "rapid"
    return "classical"


def _int_or_none(x: str | None) -> int | None:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def parse_movetext(movetext: str) -> list[dict]:
    """Split movetext into plies: [{'san', 'glyph', 'eval_cp', 'mate', 'clk'}]."""
    plies: list[dict] = []
    for m in TOKEN_RE.finditer(movetext):
        if m.group("san") is not None:
            san = m.group("san")
            glyph = None
            g = GLYPH_RE.search(san)
            if g:
                glyph = g.group(1)
                san = san[: g.start()]
            plies.append({"san": san, "glyph": glyph, "eval_cp": None, "mate": None, "clk": None})
        elif m.group("comment") is not None and plies:
            c = m.group("comment")
            e = EVAL_RE.search(c)
            if e:
                plies[-1]["eval_cp"], plies[-1]["mate"] = parse_eval(e.group(1))
            k = CLK_RE.search(c)
            if k:
                plies[-1]["clk"] = parse_clock(*k.groups())
    return plies


def game_row(headers: dict, plies: list[dict]) -> dict:
    base, inc = parse_time_control(headers.get("TimeControl", ""))
    site = headers.get("Site", "")
    try:
        start = datetime.strptime(
            headers.get("UTCDate", "") + " " + headers.get("UTCTime", ""), "%Y.%m.%d %H:%M:%S"
        )
    except ValueError:
        start = None
    return {
        "game_id": site.rsplit("/", 1)[-1],
        "start_utc": start,
        "event": headers.get("Event"),
        "white": headers.get("White"),
        "black": headers.get("Black"),
        "white_elo": _int_or_none(headers.get("WhiteElo")),
        "black_elo": _int_or_none(headers.get("BlackElo")),
        "white_rating_diff": _int_or_none(headers.get("WhiteRatingDiff")),
        "black_rating_diff": _int_or_none(headers.get("BlackRatingDiff")),
        "result": headers.get("Result"),
        "time_control": headers.get("TimeControl"),
        "base_sec": base,
        "inc_sec": inc,
        "speed": speed_from_tc(base, inc),
        "termination": headers.get("Termination"),
        "eco": headers.get("ECO"),
        "opening": headers.get("Opening"),
        "n_plies": len(plies),
        "has_clock": any(p["clk"] is not None for p in plies),
        "has_eval": any(p["eval_cp"] is not None for p in plies),
    }


def decision_events(game: dict, plies: list[dict]) -> list[dict]:
    """One row per move: who moved, clock before/after, time spent, eval before/after.

    Evals are flipped to the MOVER's point of view, so a drop always means the
    mover made their own position worse.
    """
    base, inc = game["base_sec"], game["inc_sec"]
    if base is None:
        return []
    result = game["result"]
    white_score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(result)
    clock = {"white": float(base), "black": float(base)}
    rows = []
    prev_eval_white = None  # eval after previous ply, White's view
    for i, p in enumerate(plies):
        ply = i + 1
        color = "white" if i % 2 == 0 else "black"
        sign = 1 if color == "white" else -1
        player = game[color]
        opp = "black" if color == "white" else "white"

        clk_before = clock[color]
        clk_after = p["clk"]
        spent = None
        if clk_after is not None:
            spent = clk_before - clk_after + inc
            clock[color] = clk_after

        eb = None if prev_eval_white is None else sign * prev_eval_white
        ea = None if p["eval_cp"] is None else sign * p["eval_cp"]
        wb, wa = win_pct(eb), win_pct(ea)

        mover_score = None if white_score is None else (white_score if color == "white" else 1 - white_score)

        rows.append({
            "game_id": game["game_id"],
            "start_utc": game["start_utc"],
            "player": player,
            "color": color,
            "rating": game[f"{color}_elo"],
            "opp_rating": game[f"{opp}_elo"],
            "time_control": game["time_control"],
            "base_sec": base,
            "inc_sec": inc,
            "speed": game["speed"],
            "ply": ply,
            "move_number": (ply + 1) // 2,
            "san": p["san"],
            "lichess_glyph": p["glyph"],
            "clock_before": clk_before,
            "clock_after": clk_after,
            "seconds_spent": spent,
            "clock_frac_before": clk_before / base if base else None,
            "eval_before_cp": eb,
            "eval_after_cp": ea,
            "mate_after": None if p["mate"] is None else sign * p["mate"],
            "win_before": wb,
            "win_after": wa,
            "cp_loss": None if eb is None or ea is None else
                max(-CP_CAP, min(CP_CAP, eb)) - max(-CP_CAP, min(CP_CAP, ea)),
            "win_drop": None if wb is None or wa is None else wb - wa,
            "mover_score": mover_score,
            "termination": game["termination"],
        })
        prev_eval_white = p["eval_cp"]
    return rows


def iter_games(lines):
    """Yield (headers, movetext) for each game in an iterable of PGN lines."""
    headers: dict = {}
    moves: list[str] = []
    for line in lines:
        line = line.rstrip("\n")
        if line.startswith("["):
            if moves:  # a header after movetext means a new game started
                yield headers, " ".join(moves)
                headers, moves = {}, []
            h = HEADER_RE.match(line)
            if h:
                headers[h.group(1)] = h.group(2)
        elif line.strip():
            moves.append(line)
        elif moves:
            yield headers, " ".join(moves)
            headers, moves = {}, []
    if headers or moves:
        yield headers, " ".join(moves)
