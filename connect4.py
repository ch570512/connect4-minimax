#!/usr/bin/env python3
"""Connect 4 with a curses TUI (against a minimax AI)."""

import argparse
import curses
import locale
import math
import os
import queue
import threading
import time
from collections.abc import Callable, Collection
from enum import IntEnum
from typing import Any, NamedTuple, TypeVar

locale.setlocale(locale.LC_ALL, "")

ROWS: int = 6
COLS: int = 7
EMPTY: int = 0

MINIMAX_DEPTH: int = 6  # default search depth, overridden by --depth
MAX_DEPTH: int = 12  # deepest selectable depth; `d` cycles 1..MAX_DEPTH
WIN_SCORE: float = 1_000_000.0
COLUMNS_BY_PRIORITY: tuple[int, ...] = (3, 2, 4, 1, 5, 0, 6)  # center first

# Shared types: the UI grid (row 0 is the top) and a cell position in it.
Board = list[list[int]]
CellPos = tuple[int, int]

# Bitboard layout for the AI: cell (col, row_from_bottom) is bit
# col * CELL_BITS + row; bit 6 of each group is a never-set sentinel that
# cuts off invalid vertical/diagonal runs in the shift-based win check.
CELL_BITS: int = 7
COL_MASKS: tuple[int, ...] = tuple(0x3F << (col * CELL_BITS) for col in range(COLS))
ALL_CELLS: int = sum(COL_MASKS)  # masks are disjoint, so sum == union

USE_UNICODE: bool = "UTF-8" in locale.getpreferredencoding(False).upper()

if USE_UNICODE:
    LINE_TOP: str = "┌" + "───┬" * (COLS - 1) + "───┐"
    LINE_MIDDLE: str = "├" + "───┼" * (COLS - 1) + "───┤"
    LINE_BOTTOM: str = "└" + "───┴" * (COLS - 1) + "───┘"
    VERTICAL: str = "│"
    MARKER: str = "▲"  # below the board
    MARKER_TOP: str = "▼"  # above the board, marks the same column
    STONES: dict[int, str] = {1: "●", 2: "●"}  # players differ by color here
    MONO_STONES: dict[int, str] = {1: "●", 2: "○"}  # without color, by fill
else:
    LINE_TOP = LINE_MIDDLE = LINE_BOTTOM = "+" + "---+" * COLS
    VERTICAL = "|"
    MARKER = "^"
    MARKER_TOP = "V"
    STONES = {1: "X", 2: "O"}
    MONO_STONES = STONES

if USE_UNICODE:
    SPINNER_FRAMES: tuple[str, ...] = (
        "⠋",
        "⠙",
        "⠹",
        "⠸",
        "⠼",
        "⠴",
        "⠦",
        "⠧",
        "⠇",
        "⠏",
    )
else:
    SPINNER_FRAMES = ("|", "/", "-", "\\")

SPINNER_INTERVAL_SECONDS: float = 0.12

BOARD_WIDTH: int = 1 + COLS * 4
LAYOUT_HEIGHT: int = (
    4 + ROWS * 2 + 5
)  # title/blank/top-marker/top-border + rows with dividers + marker/blank/status/2 help lines
MIN_WIDTH: int = 60
MIN_HEIGHT: int = LAYOUT_HEIGHT + 3

HELP_LINES: tuple[str, ...] = (
    "Left/Right: select | Enter: drop",
    "m: AI move | d: depth | q: quit",
)

COLOR_NAMES: dict[int, str] = {1: "Red", 2: "Yellow"}

T = TypeVar("T")


def create_board() -> Board:
    return [[EMPTY for _ in range(COLS)] for _ in range(ROWS)]


def drop(board: Board, col: int, player: int) -> int | None:
    """Drop a piece into column col.

    Return the row where the piece landed, or None if the column is full.
    """
    if not 0 <= col < COLS:
        return None

    for row in range(ROWS - 1, -1, -1):
        if board[row][col] == EMPTY:
            board[row][col] = player
            return row

    return None


def is_full(board: Board) -> bool:
    return all(board[0][col] != EMPTY for col in range(COLS))


def winning_line(board: Board, row: int, col: int) -> list[CellPos] | None:
    """Return the cells of the winning line through (row, col), else None."""
    player: int = board[row][col]

    for delta_row, delta_col in ((0, 1), (1, 0), (1, 1), (1, -1)):
        cells: list[CellPos] = [(row, col)]
        for direction in (1, -1):
            r: int = row + delta_row * direction
            c: int = col + delta_col * direction
            while 0 <= r < ROWS and 0 <= c < COLS and board[r][c] == player:
                cells.append((r, c))
                r += delta_row * direction
                c += delta_col * direction

        if len(cells) >= 4:
            return cells

    return None


def _build_window_masks() -> tuple[int, ...]:
    """One bitmask per four-cell window on the board (69 in total)."""
    masks: list[int] = []

    for delta_row, delta_col in ((0, 1), (1, 0), (1, 1), (1, -1)):
        for row in range(ROWS):
            for col in range(COLS):
                cells: list[CellPos] = [
                    (row + delta_row * step, col + delta_col * step)
                    for step in range(4)
                ]
                if not all(0 <= r < ROWS and 0 <= c < COLS for r, c in cells):
                    continue
                mask: int = 0
                for r, c in cells:
                    mask |= 1 << ((ROWS - 1 - r) + c * CELL_BITS)
                masks.append(mask)

    return tuple(masks)


WINDOW_MASKS: tuple[int, ...] = _build_window_masks()

# Precomputed squares for the 0..4 stone counts used by evaluate_bb.
_SCORE_BY_COUNT: tuple[int, ...] = (0, 1, 4, 9, 16)


class Bound(IntEnum):
    """Bounds for transposition table entries."""

    EXACT = 0
    LOWERBOUND = 1
    UPPERBOUND = 2


class TTEntry(NamedTuple):
    """One transposition table slot: searched depth, bound, score, move."""

    depth: int
    bound: Bound
    score: float
    col: int | None


# Global transposition table. Entries are cleared between games: a game is
# bounded (42 drops), so this also caps the table size, while keeping the
# move-ordering benefit within a game. Only ever touched outside of, or
# serially with, a delegated search — see the run_with_spinner invariant.
_TRANSPOSITION_TABLE: dict[tuple[int, int, int], TTEntry] = {}


def to_bitboards(board: Board) -> tuple[int, int]:
    """Convert the UI grid to (red_bb, yellow_bb) for the search."""
    red: int = 0
    yellow: int = 0

    for row, cells in enumerate(board):
        for col, cell in enumerate(cells):
            if cell:
                bit: int = 1 << ((ROWS - 1 - row) + col * CELL_BITS)
                if cell == 1:
                    red |= bit
                else:
                    yellow |= bit

    return red, yellow


def wins_on_bits(bb: int) -> bool:
    """True if the bitboard contains a run of four or more stones.

    Runs that would wrap past a column edge necessarily pass through the
    sentinel bit (always 0 in a player's board), so they never match.
    The paired-shift form saves one shift/AND per direction.
    """
    # vertical
    m = bb & (bb >> 1)
    if m & (m >> 2):
        return True
    # horizontal
    m = bb & (bb >> 7)
    if m & (m >> 14):
        return True
    # diagonal "/"
    m = bb & (bb >> 6)
    if m & (m >> 12):
        return True
    # diagonal "\\"
    m = bb & (bb >> 8)
    return bool(m & (m >> 16))


def evaluate_bb(my: int, opp: int) -> int:
    """Score from my's view: squared own stones over opponent-free windows."""
    score: int = 0

    for mask in WINDOW_MASKS:
        if opp & mask:
            continue
        score += _SCORE_BY_COUNT[(my & mask).bit_count()]

    return score


def _ordered_moves(
    occupied: int, bb: int, opp_bb: int, tt_move: int | None = None
) -> list[int]:
    """Return legal columns sorted by tactical value.

    Ordering priority: transposition-table best move, immediate wins,
    moves that block the opponent's next winning threat, then the static
    center-first order.
    """
    tt: list[int] = []
    wins: list[int] = []
    blocks: list[int] = []
    normal: list[int] = []

    for col in COLUMNS_BY_PRIORITY:
        free: int = COL_MASKS[col] & ~occupied
        if not free:
            continue
        bit: int = free & -free
        placed: int = bb | bit

        if col == tt_move:
            tt.append(col)
        elif wins_on_bits(placed):
            wins.append(col)
        elif wins_on_bits(opp_bb | bit):
            blocks.append(col)
        else:
            normal.append(col)

    return tt + wins + blocks + normal


def minimax(
    red: int, yellow: int, depth: int, alpha: float, beta: float, player: int
) -> tuple[float, int | None]:
    """Negamax with alpha-beta pruning over bitboards. Return (score, column).

    Bitboards are immutable ints: a drop is `bb | bit` and needs no undo,
    so speculative moves can never leak to the UI thread. Scores are from
    the perspective of `player`, the side to move. A forced win scores
    WIN_SCORE + depth so the AI prefers winning sooner and losing later.
    Equal scores keep the COLUMNS_BY_PRIORITY order (center first).
    Results are cached in `_TRANSPOSITION_TABLE`, which also supplies the
    move-ordering hint `tt_move` even on shallow hits.
    """
    # Check transposition table
    key = (red, yellow, player)
    tt_move: int | None = None
    if key in _TRANSPOSITION_TABLE:
        stored_depth, bound, stored_score, stored_col = _TRANSPOSITION_TABLE[key]
        tt_move = stored_col  # use for move ordering even on shallow hits
        if stored_depth >= depth:
            if bound == Bound.EXACT:
                return stored_score, stored_col
            if bound == Bound.LOWERBOUND:
                alpha = max(alpha, stored_score)
            elif bound == Bound.UPPERBOUND:
                beta = min(beta, stored_score)
            if alpha >= beta:
                return stored_score, stored_col

    if depth == 0:
        my, opp = (red, yellow) if player == 1 else (yellow, red)
        return evaluate_bb(my, opp), None

    occupied: int = red | yellow
    bb: int = red if player == 1 else yellow
    opp_bb: int = yellow if player == 1 else red
    best_score: float = -math.inf
    best_col: int | None = None
    # Window this node is searched with (after any TT narrowing); the move
    # loop mutates alpha, so bound classification must use these copies.
    entry_alpha: float = alpha
    entry_beta: float = beta

    for col in _ordered_moves(occupied, bb, opp_bb, tt_move):
        free: int = COL_MASKS[col] & ~occupied
        if not free:
            continue
        bit: int = free & -free  # lowest empty cell of the column (gravity)
        placed: int = bb | bit

        if wins_on_bits(placed):
            score: float = WIN_SCORE + depth
        elif occupied | bit == ALL_CELLS:
            score = 0.0
        elif player == 1:
            score, _ = minimax(placed, yellow, depth - 1, -beta, -alpha, 2)
            score = -score
        else:
            score, _ = minimax(red, placed, depth - 1, -beta, -alpha, 1)
            score = -score

        if score > best_score:  # strict: cutoff bounds never beat the best
            best_score = score
            best_col = col
            alpha = max(alpha, score)

        if alpha >= beta:
            break

    # Store in transposition table. A fail-high cutoff value is only a
    # lower bound on this node's value (and a cutoff also leaves
    # best_score == alpha), so check the lower-bound case first.
    bound: Bound = Bound.EXACT
    if best_score >= entry_beta:
        bound = Bound.LOWERBOUND
    elif best_score <= entry_alpha:
        bound = Bound.UPPERBOUND
    _TRANSPOSITION_TABLE[key] = TTEntry(depth, bound, best_score, best_col)
    return best_score, best_col


def computer_move(board: Board, player: int, depth: int) -> int | None:
    """Pick the AI's move; the grid is read once and searched as bitboards."""
    red, yellow = to_bitboards(board)
    _, col = minimax(red, yellow, depth, -math.inf, math.inf, player)

    if col is None:  # only possible on a full board; play anywhere legal
        col = next((c for c in range(COLS) if board[0][c] == EMPTY), None)

    return col


def safe_addstr(
    stdscr: curses.window, y: int, x: int, text: str, attr: int = 0
) -> None:
    """Write text, ignoring positions outside the window."""
    height, width = stdscr.getmaxyx()
    if not (0 <= y < height and 0 <= x < width):
        return
    try:
        stdscr.addnstr(y, x, text, width - x - 1, attr)
    except curses.error:
        pass


def add_centered(stdscr: curses.window, y: int, text: str, attr: int = 0) -> None:
    _, width = stdscr.getmaxyx()
    x: int = max(0, (width - len(text)) // 2)
    safe_addstr(stdscr, y, x, text, attr)


def init_colors() -> bool:
    """Initialize the curses color pairs. Return True if colors are enabled."""
    if "NO_COLOR" in os.environ or not curses.has_colors():
        return False

    try:
        curses.start_color()
        curses.use_default_colors()
        background: int = -1
    except curses.error:
        background = curses.COLOR_BLACK

    curses.init_pair(1, curses.COLOR_RED, background)
    curses.init_pair(2, curses.COLOR_YELLOW, background)
    curses.init_pair(3, curses.COLOR_CYAN, background)
    curses.init_pair(4, curses.COLOR_WHITE, background)
    return True


def draw(
    stdscr: curses.window,
    board: Board,
    last_move: CellPos | None,
    selected: int | None,
    status: str | tuple[str, ...],
    colors: bool,
    win_cells: Collection[CellPos] = (),
    depth: int = MINIMAX_DEPTH,
) -> bool:
    """Draw the whole TUI. Return False if the terminal is too small.

    With selected=None the in-game selection UI is omitted: both column
    markers and the controls help lines.

    `status` is one line in play; the end screen passes a tuple to put the
    outcome above the dismiss hint. Multi-line statuses are only used with
    selected=None, so they cannot run into the help block below.
    """
    stdscr.erase()
    height, width = stdscr.getmaxyx()

    if width < MIN_WIDTH or height < MIN_HEIGHT:
        message: str = f"Terminal too small - need at least {MIN_WIDTH}x{MIN_HEIGHT}."
        safe_addstr(stdscr, 0, 0, message)
        stdscr.refresh()
        return False

    if colors:
        frame_attr: int = curses.color_pair(3) | curses.A_BOLD
        title_attr: int = curses.color_pair(4) | curses.A_BOLD
        marker_attr: int = title_attr  # triangles in white, like the title
        stone_attrs: dict[int, int] = {
            1: curses.color_pair(1) | curses.A_BOLD,
            2: curses.color_pair(2) | curses.A_BOLD,
        }
        stones: dict[int, str] = STONES
    else:
        frame_attr = 0
        title_attr = curses.A_BOLD
        marker_attr = curses.A_BOLD
        stone_attrs = {1: curses.A_BOLD, 2: curses.A_BOLD}
        stones = MONO_STONES

    top: int = max(1, (height - 2 - LAYOUT_HEIGHT) // 2)
    left: int = max(2, (width - BOARD_WIDTH) // 2)

    add_centered(stdscr, top, f"Connect 4 (Minimax AI, depth {depth})", title_attr)

    # Row above the board: the top triangle of the selection marker.
    if selected is not None:
        safe_addstr(stdscr, top + 2, left + 2 + 4 * selected, MARKER_TOP, marker_attr)

    safe_addstr(stdscr, top + 3, left, LINE_TOP, frame_attr)

    # Cell row followed by a horizontal divider line (middle or bottom).
    y: int = top + 3
    for row_index, row in enumerate(board):
        y += 1

        for col_index in range(COLS + 1):
            safe_addstr(stdscr, y, left + 4 * col_index, VERTICAL, frame_attr)

        for col_index, cell in enumerate(row):
            if cell == EMPTY:
                continue

            x: int = left + 1 + 4 * col_index
            if (row_index, col_index) in win_cells:
                safe_addstr(stdscr, y, x, "[", curses.A_BOLD | frame_attr)
                safe_addstr(stdscr, y, x + 1, stones[cell], stone_attrs[cell])
                safe_addstr(stdscr, y, x + 2, "]", curses.A_BOLD | frame_attr)
            elif last_move == (row_index, col_index):
                safe_addstr(stdscr, y, x, "[", frame_attr)
                safe_addstr(stdscr, y, x + 1, stones[cell], stone_attrs[cell])
                safe_addstr(stdscr, y, x + 2, "]", frame_attr)
            else:
                safe_addstr(stdscr, y, x + 1, stones[cell], stone_attrs[cell])

        y += 1
        divider: str = LINE_BOTTOM if row_index == ROWS - 1 else LINE_MIDDLE
        safe_addstr(stdscr, y, left, divider, frame_attr)

    marker_y: int = y + 1
    if selected is not None:
        safe_addstr(stdscr, marker_y, left + 2 + 4 * selected, MARKER, marker_attr)
    status_lines: tuple[str, ...] = (status,) if isinstance(status, str) else status
    for offset, status_line in enumerate(status_lines):
        add_centered(stdscr, marker_y + 2 + offset, status_line, curses.A_BOLD)
    if selected is not None:
        for offset, line in enumerate(HELP_LINES, start=3):
            add_centered(stdscr, marker_y + offset, line, curses.A_DIM)

    stdscr.refresh()
    return True


def finish(
    stdscr: curses.window,
    board: Board,
    last_move: CellPos | None,
    status: str | tuple[str, ...],
    colors: bool,
    win_cells: Collection[CellPos] = (),
    depth: int = MINIMAX_DEPTH,
) -> int:
    """Show the end-of-game screen (no column marker); return dismiss key.

    Terminal resize events are ignored (the screen is redrawn) so that
    resizing does not accidentally start a new game.
    """
    while True:
        draw(stdscr, board, last_move, None, status, colors, win_cells, depth)
        key: int = stdscr.getch()
        if key != curses.KEY_RESIZE:
            return key


def run_with_spinner(redraw: Callable[[str], object], work: Callable[[], T]) -> T:
    """Run work in a worker thread while animating a thinking spinner.

    redraw(status) repaints the screen. Return the worker's result.
    """
    events: queue.Queue[tuple[str, Any]] = queue.Queue()

    def worker() -> None:
        try:
            result: T = work()
        # Catch-all at the thread boundary, by design.
        except Exception as error:  # noqa: BLE001  pylint: disable=broad-exception-caught
            events.put(("error", str(error)))
        else:
            events.put(("done", result))

    threading.Thread(target=worker, daemon=True).start()

    started: float = time.monotonic()
    frame: str = SPINNER_FRAMES[0]

    while True:
        try:
            kind, payload = events.get(timeout=SPINNER_INTERVAL_SECONDS)
        except queue.Empty:
            index: int = int((time.monotonic() - started) / SPINNER_INTERVAL_SECONDS)
            frame = SPINNER_FRAMES[index % len(SPINNER_FRAMES)]
            redraw(f"{frame} Thinking")
            continue

        if kind == "done":
            return payload
        raise RuntimeError(payload)


def next_depth(depth: int) -> int:
    """Cycle the search depth: 1, 2, ..., MAX_DEPTH, then back to 1."""
    return 1 if depth >= MAX_DEPTH else depth + 1


def run_game(stdscr: curses.window, initial_depth: int) -> None:
    stdscr.keypad(True)
    try:
        curses.curs_set(0)
    except curses.error:
        pass

    colors: bool = init_colors()
    selected: int = COLS // 2
    depth: int = initial_depth  # `d` cycles this while playing

    while True:  # one iteration = one game
        board: Board = create_board()
        _TRANSPOSITION_TABLE.clear()  # fresh search state for the new game
        # Yellow opens every game and Yellow is the human's color, so the
        # human always makes the first move; `m` hands that move (or any
        # other) to the engine, which then plays that color while the human
        # takes the other.
        player: int = 2
        last_move: CellPos | None = None
        status: str = "Your turn (Yellow)."
        outcome: str = ""  # set by every break; only read on the end screen
        win_cells: frozenset[CellPos] = frozenset()
        # True right after the human dropped with Enter: the computer is
        # then owed exactly one reply move of the other color.
        pending_reply: bool = False

        while True:
            # The reply frame hides the selection UI, as on the end screen.
            show_selected: int | None = None if pending_reply else selected
            visible: bool = draw(
                stdscr,
                board,
                last_move,
                show_selected,
                status,
                colors,
                depth=depth,
            )

            def computer_turn(
                current: int,
                snap_board: Board,
                snap_last: CellPos | None,
                search_depth: int,
            ) -> int | None:
                """Let the engine play the move of side `current`.

                Used for the `m` key (the computer plays the current
                move; the human takes over the other color) and for the
                automatic single reply that follows every Enter drop.
                The depth is an argument so the per-turn closures never
                capture the rebindable `depth` local (ruff B023).
                """

                def redraw_spinner(spinner_status: str) -> None:
                    draw(
                        stdscr,
                        snap_board,
                        snap_last,
                        None,
                        spinner_status,
                        colors,
                        depth=search_depth,
                    )

                # The search works on immutable bitboards built from the
                # grid, so the worker only ever reads `snap_board` — spinner
                # redraws cannot show mid-search "ghost discs".
                turn_col: int | None = run_with_spinner(
                    redraw_spinner,
                    lambda: computer_move(snap_board, current, search_depth),
                )

                # Drop keystrokes buffered while thinking; the next turn
                # must start from a clean slate.
                try:
                    curses.flushinp()
                except curses.error:
                    pass
                return turn_col

            set_reply: bool = False
            if pending_reply:
                col: int | None = computer_turn(player, board, last_move, depth)
                pending_reply = False
                if col is None:  # full board; only reachable in odd states
                    outcome = "Draw!"
                    break
            else:
                if not visible:
                    key: int = stdscr.getch()
                    if key in (ord("q"), ord("Q")):
                        return
                    continue

                key = stdscr.getch()

                if key in (ord("q"), ord("Q")):
                    return
                if key == curses.KEY_LEFT:
                    selected = max(0, selected - 1)
                    continue
                if key == curses.KEY_RIGHT:
                    selected = min(COLS - 1, selected + 1)
                    continue
                if key in (ord("d"), ord("D")):
                    depth = next_depth(depth)
                    continue
                if key in (ord("m"), ord("M")):
                    col = computer_turn(player, board, last_move, depth)
                    if col is None:
                        outcome = "Draw!"
                        break
                elif key not in (10, 13, curses.KEY_ENTER):
                    continue
                else:
                    col = selected
                    set_reply = True

            row: int | None = drop(board, col, player)
            if row is None:
                status = "This column is full - choose another one."
                continue

            last_move = (row, col)

            win_line: list[CellPos] | None = winning_line(board, row, col)
            if win_line is not None:
                outcome = f"{COLOR_NAMES[player]} wins!"
                win_cells = frozenset(win_line)
                break

            if is_full(board):
                outcome = "Draw!"
                break

            player = 3 - player
            if set_reply:
                # Every player move is followed by exactly one computer
                # move of the other color.
                pending_reply = True
                status = "Thinking"
            else:
                # After a computer move (m or reply) the human is up -
                # with `m` that means the *other* color: the sides switch.
                status = f"Your turn ({COLOR_NAMES[player]})."

        # The end screen: the outcome on its own line, the dismiss hint below.
        end_status: tuple[str, ...] = (
            outcome,
            "Press a key to start over, q for quit.",
        )
        key = finish(
            stdscr,
            board,
            last_move,
            end_status,
            colors,
            win_cells,
            depth,
        )
        # Only q quits; any other key (including `d`) starts over, and the
        # depth carries over unchanged into the next game.
        if key in (ord("q"), ord("Q")):
            return


def parse_args() -> argparse.Namespace:
    """Parse command-line options."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="connect4.py",
        description="Connect 4 with a curses TUI, played against a "
        "minimax AI (negamax with alpha-beta pruning).",
    )
    parser.add_argument(
        "-d",
        "--depth",
        type=int,
        metavar="N",
        default=MINIMAX_DEPTH,
        help=f"AI search depth in plies, 1-{MAX_DEPTH} (default: %(default)s). "
        "Higher is stronger but slower: each extra ply typically "
        "multiplies the search time by ~3-5.",
    )
    args: argparse.Namespace = parser.parse_args()
    if not 1 <= args.depth <= MAX_DEPTH:  # beyond MAX_DEPTH, pure Python crawls
        parser.error(f"--depth must be between 1 and {MAX_DEPTH}")
    return args


def main() -> None:
    args: argparse.Namespace = parse_args()
    curses.wrapper(run_game, args.depth)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
