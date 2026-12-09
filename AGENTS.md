# AGENTS.md

Guidance for AI coding agents working in this repository.

## What this project is

Connect 4 with a curses TUI and a minimax AI: the human plays one color and
the computer auto-answers every player move with one move of the other
color; `m` hands the current move to the AI and switches sides. **One file** —
`connect4.py` — plus README/AGENTS docs. Pure Python standard library, no
dependencies, no config files, no network access, no package metadata (no
`requirements.txt` or `pyproject.toml`), no remote configured.

## Run and verify

```sh
python3 connect4.py                        # needs a terminal ≥ 60x24
python3 connect4.py --depth 3              # CLI depth 1-12 (default MINIMAX_DEPTH)
python3 connect4.py --help
python3 -m py_compile connect4.py
```

There is no test suite and no lint configuration in the repo — verification
is scripted against the module (importing `connect4` does **not** start
curses, so logic functions are directly callable from any script).

- **Logic checks** (grid rules: `drop`, `is_full`, `winning_line`; AI:
  `to_bitboards`, `wins_on_bits`, `evaluate_bb`, `minimax`, `computer_move`):
  build boards with
  `[[2 if ch == "Y" else 1 if ch == "R" else 0 for ch in row] for row in [".......", ...]]`.
  Keep boards **gravity-realistic** and every literal exactly 7 chars, or
  tests assert on nonsense.
- **Rendering checks**: call `draw(..., colors=False)` with a fake screen
  implementing `getmaxyx()`, `erase()`, `refresh()` and
  `addnstr(y, x, text, n, attr)` writing into a character grid.
- **Full-game smoke test**: drive the TUI through `pty.fork()`, set size via
  `termios.TIOCSWINSZ`, write key bytes, and scan the ANSI-stripped output
  for `"Connect 4"`, `"Your turn"`, `"start over"`. Curses redraws
  *incrementally* — accumulate output across the whole session before
  asserting; a single read shows only changed cells. Column selection is
  arrow-key driven, so send **application-mode** sequences (`ESC O C` /
  `ESC O D` for right/left — `keypad(True)` puts xterm in that mode; plain
  CSI (`ESC [ C`) arrives but never decodes to `KEY_RIGHT`, and the game
  just refills one column and reports "column full"). The `m` key is a
  plain byte and works everywhere.
- **Minimum behavioral checks**: AI takes an immediate win and blocks
  immediate horizontal/vertical threats; self-play (`computer_move(board,
  player, depth)` for both sides) terminates at a win or draw; an
  empty-board move stays well under 1 s at the default depth.
- **Depth key check**: `next_depth` must wrap 12 → 1; driving `run_game`
  with a fake screen (`d` … `Enter`) must call `computer_move` at the new
  depth; each `HELP_LINES` entry must stay ≤ 59 chars (see the `draw()`
  invariant).
- **Opening check**: `run_game` must offer the human the first move of
  every game as Yellow and must not call `computer_move` before the first
  key; `m` on that move calls the engine for Yellow and leaves the human
  Red; a fresh game after the end screen opens with Yellow again.

### Lint baseline — keep clean (uses the repo `.venv`, which is self-ignored)

```sh
.venv/bin/ruff check connect4.py          # All checks passed; ruff >= 0.17 has B023 on by default
.venv/bin/python -m pyflakes connect4.py  # silent
.venv/bin/python -m pylint --disable=C0114,C0115,C0116,C0301,R0912,R0913,R0914,R0915,R0917 connect4.py   # 10.00/10
.venv/bin/pyright connect4.py             # 0 errors
```

If `.venv` is missing: `python3 -m venv .venv && .venv/bin/pip install ruff pyflakes pylint pyright`.

The pylint disable list encodes accepted trade-offs of this file (long
comment lines; `draw()`/`run_game()` arity and branch count). Never add
new errors/warnings outside it.

## Layout and style

`connect4.py`, top to bottom: constants (incl. bitboard layout:
`CELL_BITS`, `COL_MASKS`, `ALL_CELLS`) → grid rules (`create_board`, `drop`,
`is_full`, `winning_line` — UI layer only) → AI (`WINDOW_MASKS`,
`to_bitboards`, `wins_on_bits`, `evaluate_bb`, `minimax`, `computer_move`)
→ UI (`safe_addstr`, `add_centered`, `init_colors`, `draw`,
`finish`, `run_with_spinner`, `next_depth`, `run_game`, `parse_args`, `main`). Search
strength is the `--depth` CLI flag (`parse_args`) and the in-game `d` key
(both bounded by `MAX_DEPTH`); the `MINIMAX_DEPTH` constant is only the
default. Style: docstrings on
nontrivial functions, **fully type-annotated** (module constants, function
signatures, and assigned locals; type aliases `Board`/`CellPos`; `TypeVar`
for the spinner's generic return — Python 3.10 is the floor, so no PEP 695
`def f[T]` syntax). Loop targets and tuple-unpacking assignments stay
unannotated (not annotatable).

## Invariants and gotchas — read before touching the AI

- Board (UI): `board[row][col]`, row 0 is the **top**, `1` = Red, `2` =
  Yellow, `EMPTY = 0`; `3 - player` flips sides. **Yellow always opens**,
  and Yellow is the human's color: every game starts with `player = 2` and
  the human to move, so the human always makes the first move. `m` on that
  move hands it to the engine, which then plays Yellow while the human
  takes Red. The human is offered every turn that is not an auto-reply:
  `Enter` drops for the side to move and sets `pending_reply`, and the
  loop top then makes the computer answer with **exactly one move** of
  the other color via `computer_turn()` (status `Thinking`, selection UI
  hidden). `m`/`M` instead hands the *current* move to the engine — one
  disc, **no chained reply** — after which the human is presented the
  other color, i.e. the sides switch (pressing `m` on the opening Yellow
  move makes the human Red). Status is
  `Your turn ({COLOR_NAMES[player]}).`; outcomes are color-named
  `f"{COLOR_NAMES[player]} wins!"`. `computer_turn()` takes the player
  id and board/last-move **snapshots as arguments** (no per-turn closures
  capturing rebound loop variables, so ruff B023 stays quiet).
  `computer_move` itself works for either side.
  AI bitboards: `bit = col * CELL_BITS + (ROWS - 1 - row)`, one int per
  player; **the sentinel bit (index 6 within each column group) must stay
  unset in player boards** — the four shift/AND win checks rely on those
  zeroes to reject edge-crossing runs.
- **`d` cycles the search depth** (`next_depth`: 1 → 2 → … → `MAX_DEPTH`
  → 1) on the human's turn only. On the end screen it is just another
  "press a key" dismiss key, so the depth carries over unchanged into the
  next game. `depth` is a rebindable local of `run_game`, so
  `computer_turn` takes it as a `search_depth` argument — referencing the
  loop-rebound `depth` from a per-turn closure trips ruff B023.
  `MAX_DEPTH` is the single source of truth for the cycle and the
  `--depth` bound. The headline renders the current depth, so the key
  needs no status message.
- **Two win/eval representations must agree.** `wins_on_bits` (search) and
  `winning_line` (UI) implement the same rule; `evaluate_bb` counts the
  same 69 windows the old grid code did. Note `wins_on_bits` scans the
  whole board while `winning_line` checks only through one cell — they can
  differ only on already-won grids, which the game loop never feeds to the
  search; equivalence tests must sample in-game positions. If you touch
  either, cross-check them on random self-play positions. The game loop uses
  `winning_line(board, row, col) is not None` as its end-of-game check and
  stores the result before `frozenset(...)`; a bare
  `frozenset(winning_line(...))` breaks pyright (`Optional` argument).
- **Alpha-beta bounds are not exact scores.** In fail-soft negamax, a child
  that cuts off returns a bound; after negation at the parent such values are
  always `≤` the parent's current `alpha`, which is why score updates must
  use the strict `if score > best_score:`. A real bug once came from
  randomizing among "tied" scores: a cutoff *bound* tied the true best score
  and the AI skipped a forced block. Ties are broken by
  `COLUMNS_BY_PRIORITY` (center-first), never by randomness.
- **Transposition-table bound flags need the entry window.** `minimax`
  stores `(depth, Bound, score, col)` in `_TRANSPOSITION_TABLE`. Bound
  classification must use `entry_alpha`/`entry_beta`, the window after any
  TT narrowing and *before* the move loop mutates `alpha`, and a fail-high
  value is a `LOWERBOUND` (check it first: a cutoff also leaves
  `best_score == alpha`). Classifying against the mutated `alpha` once
  tagged *every* entry as `UPPERBOUND`, which is unsound and changed
  depth-6 root scores; cross-check against a no-TT reference or confirm
  that all three bound types get stored.
- `_TRANSPOSITION_TABLE` is cleared at the start of every game in
  `run_game()` (right where `board` is rebound). Keep it that way: a game
  is bounded (42 drops), so clearing per game also caps the table size —
  entries from prior games never repeat positions, so they are pure memory
  waste. Don't add a size cap or evict mid-game; just clear per game.
- `minimax` operates on **immutable ints** — a drop is `bb | bit`, there is
  no undo, and speculative positions are values the UI can never observe.
  Never reintroduce in-place board mutation into the search path (that is
  what used to cause ghost discs in spinner redraws).
- Full-board draws are detected **after each drop** inside `minimax`
  (`elif occupied | bit == ALL_CELLS: score = 0.0`), so it never recurses
  onto a full board. `computer_move` returns `None` only when handed an
  already-full grid.
- `run_game()` loops over **multiple games**: the end screen shows the
  outcome on one line and "Press a key to start over, q for quit." below it,
  then returns `finish()`'s key;
  only `q`/`Q` exits, anything else continues the outer loop, which rebinds
  `board`/`player`/`last_move`. Engine turns get their inputs as
  `computer_turn` arguments; any other closure created per turn must capture
  rebound loop variables as default arguments — plain references trip ruff
  B023. End messages must say "start over", not "exit". `computer_turn`
  annotates its `run_with_spinner` result (`turn_col: int | None`) — an
  unannotated assignment from that generic call once made pyright report an
  inference cycle; keep the explicit annotations.
- `draw()` emits *cell row → divider line* pairs, so the board block is
  `ROWS * 2 + 1` lines tall. Any geometry change must keep `LAYOUT_HEIGHT`
  (and therefore `MIN_HEIGHT`, the "Terminal too small" check, and vertical
  centering) consistent. Stones get `[x]` brackets inside a 4-column cell —
  do not add wider decorations. `selected=None` hides the whole in-game
  selection UI — the `▲`/`▼` column markers and the `HELP_LINES` controls
  rows; `finish()` and every computer-reply frame use that. Each
  `HELP_LINES` entry is centered and must stay at most 59 characters so it
  still fits `MIN_WIDTH` (60): curses drops the last column, so one char
  more would silently cut off the tail. The help block is **two** lines,
  which is why the post-board term of `LAYOUT_HEIGHT` is 5 (marker, blank,
  status, help, help) instead of 4. `status` is a `str | tuple[str, ...]`:
  one line in play, two on the end screen (outcome, then the dismiss hint).
  Multi-line statuses are only passed with `selected=None`, so they occupy
  the rows the help block would use — never make an in-game status
  multi-line without reworking that layout. After the spinner returns,
  `run_game()` calls `curses.flushinp()` (module-level function — window
  objects have no `flushinp` attribute) to drop keystrokes buffered while
  thinking — keep it, or a key typed during the delegated search leaks
  into the human's next `getch()`. All writes go through `safe_addstr` /
  `add_centered`, never raw `stdscr.addstr`, so narrow terminals survive.
- **The delegated move is a daemon thread** via `run_with_spinner` (`m`/`M`
  on either color's turn, and every automatic reply): the worker only
  *reads* the grid snapshot it is given (`computer_move` converts it to
  bitboards, which are values), so a race with spinner redraws is
  structurally impossible. Keep it that way — never mutate grid state from
  the worker, and never touch UI state there. The one piece of shared state
  the search does touch is `_TRANSPOSITION_TABLE` (read and written by
  `minimax`, cleared per game by `run_game`); that stays safe only because
  searches are serialized — the spinner blocks until the worker finishes
  and the per-game clear happens between games, never during a search. If
  you ever run searches concurrently, the table needs a lock (or per-
  game tables passed into the search).
- **Without color** (`NO_COLOR`, or no curses colors), players must stay
  distinguishable: `MONO_STONES` renders filled `●` vs. hollow `○` (ASCII:
  `X`/`O`). Colorized mode uses the same glyph for both players.

## Commit hygiene

Short imperative subject with an optional body (see history: "Start a new
game from the end screen"). Keep `connect4.py` changes self-contained and
update the README whenever behavior or tuning knobs change. Do not add
`Co-authored-by` trailers to commits.
