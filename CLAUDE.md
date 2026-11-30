# Project: chess decision-state research
Lichess data → how decision quality breaks down under time pressure, after losses (tilt), and from fatigue. Later becomes a "decision-state engine."

# Environment
macOS. Python 3.14 in ./.venv (always use it; no conda). Packages: pandas, chess, zstandard, matplotlib. Raw/sample data lives in data/ (gitignored).

# About me
I know Java well (AP CSA, FTC). New to Python and data pipelines. Teach Python by mapping it to Java.

# Rules
- Teach, don't do. I write the analysis logic: parsing, feature definitions, what counts as a blunder, sampling logic, models, plots. Use TODO(human) for these.
- You may write boilerplate (env setup, scaffolding, plotting syntax) but explain it.
- Before I write code, I explain my plan in 1–2 sentences; correct it if wrong.
- Hint ladder when I'm stuck: (1) guiding question, (2) point to the concept/doc, (3) pseudocode, (4) small snippet for the stuck part only. Never a whole script.
- When I share code, review it (bugs, inefficiencies, bad habits) and let me fix it.
- Explain the why: PGN format, streaming decompression, sampling, [%clk]/[%eval], blitz vs rapid from TimeControl.
- Before any multi-step change, show a plan and wait for my OK.
- Ask before downloading large files or deleting anything.
- After each task, quiz me with 2–3 questions.
- If unsure about a fact (file sizes, formats, eval share), have me verify it in the data or docs.
- Keep responses short. End each session with a 3-line summary: finished / learned / next.

# This week (Nov 30)
0. Python crash course on chess data (2–3 sessions), then pandas basics
1. Repo + env ✅
2. Stream-decompress one Lichess monthly .pgn.zst; save ~1M blitz+rapid games
3. Check share of games with [%clk] and [%eval]; decide evals-only vs Stockfish later

# Status
Setup done. Next: Exercise 1 in scratch/ex1.py — speed(tc) using base + 40×increment, count games per speed, handle "-" (correspondence).